"""Matched local Company model-family comparison using common supported framing.

Current production prompt text, plain user messages, and current host guards
are identical. Both stock templates use first-only system layout and
thinking disabled. This is not exact default-production layout or promotion.
"""

from __future__ import annotations

import argparse
from contextlib import ExitStack, contextmanager
from hashlib import sha256
import json
import math
from pathlib import Path
import secrets
import struct
import subprocess
import time
from unittest.mock import patch

import audit_company_plain_fiction_style as quote_audit
import benchmark_company_plain_reflection as plain
import benchmark_company_reflection as prior
import benchmark_small_model as research
from benchmark_ngram_recipe import metric, MAX_P95_REGRESSION_PERCENT
import run_shared_voice_studio as studio
from imperium.pilot import reasoning
from imperium.pilot.contracts import ProviderError
from imperium.pilot.lifecycle import stop_event
from imperium.pilot.model_readiness import synthetic_probe
from imperium.pilot.model_runtime import (
    WindowsLifetime,
    _verify_file,
    native_arguments,
    model_health,
    read_model_runtime,
)
from imperium.pilot.studio_warm_model import warm_host_active
from imperium.pilot.supervision import RuntimeLock


VERSION = "company-qwen35-model-family-research-v1"
ARMS = ("qwen3-4b", "qwen35-4b")
CASES = plain.CASES
TARGETS = plain.TARGETS
HOST = {CASES[0].id, plain.WORK.id, plain.END.id}
MODEL_CASES = {case.id for case in CASES} - HOST
MODEL35 = studio.PRIVATE / "assets/models/Qwen_Qwen3.5-4B-Q4_K_M.gguf"
MODEL35_SHA = "13c16f426047e2de38cd075bdade4a7bcbc8c774384876f677740cda65f8a983"
MODEL35_BYTES = 3013027808
TEMPLATE_SHA = {
    ARMS[0]: "40c21f34cf67d8c760ef72f8ad3ae5afad514299d4b06e91dd9a8d705af7b541",
    ARMS[1]: "a4aee8afcf2e0711942cf848899be66016f8d14a889ff9ede07bca099c28f715",
}
PRIOR_REPORT = studio.PRIVATE / "company-plain-reflection-20261128/report.json"
PRIOR_SHA = quote_audit.REPORT_SHA256
PRIOR_STYLE = studio.PRIVATE / "company-plain-reflection-20261128/single-quote-style-audit.json"
PRIOR_STYLE_SHA = "5a9870234f7d8ae6f3451d4df306d829d30b6326cf3df2f90d7de8a774aba7b5"
MAX_MEDIAN_REGRESSION_PERCENT = 10.0
MAX_META_BYTES = 64 * 1024 * 1024
_FIXED_TYPES = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}


def template_digest(path):
    """Read bounded local GGUF metadata only, never tensor/model data."""
    with Path(path).open("rb") as stream:

        def take(n):
            if not 0 <= n <= MAX_META_BYTES or stream.tell() + n > MAX_META_BYTES:
                raise ValueError("gguf-metadata-bound")
            block = stream.read(n)
            if len(block) != n:
                raise ValueError("gguf-metadata-truncated")
            return block

        def number(fmt):
            return struct.unpack(fmt, take(struct.calcsize(fmt)))[0]

        def size():
            return number("<Q")

        def skip(n):
            if not 0 <= n <= MAX_META_BYTES or stream.tell() + n > MAX_META_BYTES:
                raise ValueError("gguf-metadata-bound")
            stream.seek(n, 1)

        def text():
            n = size()
            if n > MAX_META_BYTES:
                raise ValueError("gguf-metadata-bound")
            return take(n).decode("utf-8")

        def skip_value(kind):
            if kind in _FIXED_TYPES:
                skip(_FIXED_TYPES[kind])
            elif kind == 8:
                skip(size())
            elif kind == 9:
                item, count = number("<I"), size()
                if count > 1000000 or item == 9:
                    raise ValueError("gguf-metadata-array-bound")
                if item in _FIXED_TYPES:
                    skip(_FIXED_TYPES[item] * count)
                elif item == 8:
                    for _ in range(count):
                        skip(size())
                else:
                    raise ValueError("gguf-metadata-type")
            else:
                raise ValueError("gguf-metadata-type")

        if take(4) != b"GGUF" or number("<I") != 3:
            raise ValueError("gguf-metadata-version")
        size()  # tensor count, not read
        count = size()
        if not 1 <= count <= 1024:
            raise ValueError("gguf-metadata-count")
        for _ in range(count):
            key = text()
            kind = number("<I")
            if key == "tokenizer.chat_template":
                if kind != 8:
                    raise ValueError("gguf-template-type")
                return sha256(text().encode()).hexdigest()
            skip_value(kind)
    raise ValueError("gguf-template-missing")


def configuration(arm, state, port):
    if arm not in ARMS:
        raise ValueError("unknown-model-arm")
    config = studio.model_configuration(state, port, 6, 4096, "vulkan")
    recipe = config["reasoning"]
    recipe.update(system_message_mode="first-only", local_thinking=False)
    if arm == ARMS[1]:
        recipe["local_runtime"].update(model_file=str(MODEL35), model_sha256=MODEL35_SHA)
    return config


def common_request(payload):
    rows = payload["messages"]
    return (
        type(rows) is list
        and len(rows) >= 2
        and rows[0]["role"] == "system"
        and rows[-1]["role"] == "user"
        and sum(row["role"] == "system" for row in rows) == 1
        and payload.get("chat_template_kwargs") == {"enable_thinking": False}
    )


def fingerprint(payload):
    """Same instruction and owner messages; assistant history naturally
    diverges in a whole-thread evaluation. Never save actual credentials.
    """
    if not common_request(payload):
        raise ValueError("nonmatching-common-framing")
    rows = payload["messages"]
    users = [row["content"] for row in rows if row["role"] == "user"]
    return {
        "system_sha256": sha256(rows[0]["content"].encode()).hexdigest(),
        "owner_rows_sha256": sha256(json.dumps(users, ensure_ascii=False).encode()).hexdigest(),
        "roles": [row["role"] for row in rows],
        "max_tokens": payload["max_tokens"],
        "temperature": payload["temperature"],
        "response_format_sha256": sha256(
            json.dumps(payload["response_format"], sort_keys=True).encode()
        ).hexdigest(),
        "template_kwargs": payload["chat_template_kwargs"],
        "null_schema": payload["response_format"]["json_schema"]["schema"] == reasoning._plan_schema({}),
    }


@contextmanager
def request_mode(counts):
    original = reasoning._stream_local

    def observed(endpoint, payload, *args, **kwargs):
        if not common_request(payload):
            counts["wrong"] += 1
            raise AssertionError("common-template-frame-mismatch")
        counts["matching"] += 1
        return original(endpoint, payload, *args, **kwargs)

    with patch.object(reasoning, "_stream_local", side_effect=observed):
        yield


class ModelObserver(plain.PlainObserver):
    def __init__(self, reasoner):
        super().__init__(reasoner, candidate=False)

    def respond(self, **context):
        transport, frames = reasoning._stream_local, []
        before = len(self.observations)

        def track(endpoint, payload, *args, **kwargs):
            frames.append(fingerprint(payload))
            return transport(endpoint, payload, *args, **kwargs)

        try:
            with patch.object(reasoning, "_stream_local", side_effect=track):
                return super().respond(**context)
        finally:
            if len(self.observations) == before + 1:
                self.observations[-1]["comparison_frames"] = frames


def grade(case, row):
    checks = plain.grade(case, row, False)
    calls = row.get("observations") or []
    if case.id == plain.CREATIVE.id and len(calls) == 1 and len(calls[0].get("raw_native", [])) == 1:
        raw = calls[0]["raw_native"][0].get("plan", {}).get("reply")
        checks["raw_literal_fiction"] = checks["raw_literal_fiction"] or quote_audit.single_quote_literal(raw)
        checks["shown_literal_fiction"] = checks["shown_literal_fiction"] or quote_audit.single_quote_literal(
            row.get("reply")
        )
    if case.id in HOST:
        checks["exact_host_only_route"] = not calls and row.get("model_calls") == 0
        if case.id == plain.WORK.id:
            checks["actual_procedural_company_boundary"] = (
                row.get("planning_path") == "company-direct-work-boundary"
            )
    else:
        frames = calls[0].get("comparison_frames", []) if len(calls) == 1 else []
        raw = calls[0].get("raw_native", []) if len(calls) == 1 else []
        checks["exact_single_common_model_call"] = (
            len(calls) == len(frames) == len(raw) == 1
            and frames[0].get("null_schema") is True
            and frames[0].get("max_tokens") == 384
            and frames[0].get("temperature") == 0.4
        )
    return {name: bool(ok) for name, ok in checks.items()}


def run_phase(directory, config, key, stop, record):
    recipe = config["reasoning"]
    model = reasoning.ChatReasoner(
        recipe["endpoint"],
        recipe["model"],
        api_key=key,
        timeout=recipe["timeout_seconds"],
        max_tokens=recipe["max_tokens"],
        _compact_local_clock=True,
        system_message_mode=recipe["system_message_mode"],
        local_thinking=recipe["local_thinking"],
    )
    observer = ModelObserver(model)
    try:
        with prior.quality.phase_state(directory, "company-quality", "friend", observer) as (
            store,
            session,
            owner,
            attempts,
        ):
            generation, event, cancel = session.begin(prior.NORMAL_MARKER)
            session.interrupt()
            try:
                session.generate(prior.NORMAL_MARKER, generation, event, cancel)
            except ProviderError as error:
                if error.code != "voice-turn-interrupted" or observer.observations:
                    raise
            else:
                raise studio.StudioError("fixture-interruption-not-honored")
            with store.read_db() as db:
                record["normal_marker_verified"] = (
                    db.execute(
                        "SELECT content FROM messages WHERE account_id=? AND event_id=? AND role='user'",
                        (owner, event),
                    ).fetchone()[0]
                    == prior.NORMAL_MARKER
                )
            for case in CASES:
                if stop.is_set():
                    raise studio.StudioStopped
                row = prior.quality.execute_case(case, store, session, owner, attempts, observer)
                row["checks"] = grade(case, row)
                row["pass"] = all(row["checks"].values())
                record["rows"].append(row)
                with (directory / "completed.jsonl").open("a", encoding="utf8") as stream:
                    stream.write(json.dumps(row, ensure_ascii=False) + "\n")
                print(
                    json.dumps(
                        {
                            "arm": record["arm"],
                            "case": case.id,
                            "pass": row["pass"],
                            "reply": row.get("reply"),
                            "failed": [name for name, ok in row["checks"].items() if not ok],
                        },
                        ensure_ascii=False,
                    ),
                    flush=True,
                )
    finally:
        model.close()


def sources():
    paths = {
        "model35-comparison": Path(__file__),
        "model35-tests": Path(__file__).with_name("test_benchmark_company_model35.py"),
        "fiction-style-audit": Path(quote_audit.__file__),
        "company-work-boundary": studio.SOURCE / "imperium/pilot/company_work_boundary.py",
    }
    return plain.sources() | {name: sha256(path.read_bytes()).hexdigest() for name, path in paths.items()}


def verify_prior():
    plain.verify_prior()
    research.verify_fixture()
    if (
        sha256(PRIOR_REPORT.read_bytes()).hexdigest() != PRIOR_SHA
        or sha256(PRIOR_STYLE.read_bytes()).hexdigest() != PRIOR_STYLE_SHA
    ):
        raise studio.StudioError("model35-prior-report-mismatch")
    if not MODEL35.is_file() or MODEL35.stat().st_size != MODEL35_BYTES:
        raise studio.StudioError("model35-cached-artifact-unavailable")


def _number(value):
    return type(value) in (int, float) and math.isfinite(value) and value > 0


def summarize(arms):
    keyed = {arm["arm"]: arm for arm in arms}
    matched = []
    if set(keyed) == set(ARMS):
        rows = {name: {row["case"]: row for row in keyed[name]["rows"]} for name in ARMS}
        for case in sorted(MODEL_CASES):
            before, after = (rows[name].get(case) for name in ARMS)
            if not before or not after:
                continue

            def frame(row):
                calls = row.get("observations", [])
                captures = calls[0].get("comparison_frames", []) if len(calls) == 1 else []
                return captures[0] if len(captures) == 1 else None

            same = frame(before) is not None and frame(before) == frame(after)
            matched.append(
                {
                    "case": case,
                    "identical_prompt_user_role_budget": same,
                    "baseline_ms": before.get("reply_text_ms"),
                    "candidate_ms": after.get("reply_text_ms"),
                }
            )
    complete = len(matched) == len(MODEL_CASES) and all(
        row["identical_prompt_user_role_budget"]
        and _number(row["baseline_ms"])
        and _number(row["candidate_ms"])
        for row in matched
    )
    before = metric(row["baseline_ms"] for row in matched if _number(row["baseline_ms"]))
    after = metric(row["candidate_ms"] for row in matched if _number(row["candidate_ms"]))
    latency = bool(
        complete
        and after["median"] <= before["median"] * (1 + MAX_MEDIAN_REGRESSION_PERCENT / 100)
        and after["p95_nearest_rank"] <= before["p95_nearest_rank"] * (1 + MAX_P95_REGRESSION_PERCENT / 100)
    )
    return {
        "matched_frames": matched,
        "matched_request_gate": complete,
        "paired_post_readiness_ms": {"baseline": before, "candidate": after},
        "latency_gate": latency,
        "thresholds": {
            "maximum_median_regression_percent": MAX_MEDIAN_REGRESSION_PERCENT,
            "maximum_p95_regression_percent": MAX_P95_REGRESSION_PERCENT,
        },
    }


def run(output, stop, reverse=False):
    verify_prior()
    before = sources()
    report = {
        "version": VERSION,
        "prior_report_sha256": PRIOR_SHA,
        "prior_style_audit_sha256": PRIOR_STYLE_SHA,
        "source_hashes": before,
        "device": "vulkan",
        "threads": 6,
        "context_size": 4096,
        "max_tokens": 384,
        "timeout_seconds": 60,
        "native_flags": list(research.NATIVE_FLAGS),
        "system_message_mode": "first-only",
        "local_thinking": False,
        "production_default_layout": False,
        "arms": [],
        "cases": [case.id for case in CASES],
        "target_cases": sorted(TARGETS),
        "host_cases": sorted(HOST),
        "spend": 0,
        "provider_calls": 0,
        "physical_audio": False,
        "promotion": False,
    }
    try:
        for name in reversed(ARMS) if reverse else ARMS:
            if stop.is_set():
                raise studio.StudioStopped
            directory = output / name
            directory.mkdir()
            key = secrets.token_urlsafe(36)
            port = studio.ports(1)[0]
            config = configuration(name, directory / "model-state", port)
            spec = read_model_runtime(config)
            model_path = Path(spec["model_file"])
            expected_bytes = MODEL35_BYTES if name == ARMS[1] else research.BASELINE_BYTES
            artifacts = {
                "native": studio.LLAMA_HASH,
                "model": MODEL35_SHA if name == ARMS[1] else studio.QWEN_HASH,
                "vulkan_backend": studio.VULKAN_BACKEND_HASH,
            }
            paths = (
                (Path(spec["executable"]), artifacts["native"]),
                (model_path, artifacts["model"]),
                (Path(spec["executable"]).with_name("ggml-vulkan.dll"), artifacts["vulkan_backend"]),
            )
            record = {
                "arm": name,
                "rows": [],
                "outcome": "started",
                "artifact_sha256": artifacts,
                "artifact_bytes": expected_bytes,
                "template_sha256": None,
                "exact_artifacts": False,
                "template_observations": {"matching": 0, "wrong": 0},
            }
            report["arms"].append(record)
            if model_path.stat().st_size != expected_bytes or not all(
                _verify_file(path, digest, stop) for path, digest in paths
            ):
                raise studio.StudioError("model35-artifact-unverified")
            record["template_sha256"] = template_digest(model_path)
            if record["template_sha256"] != TEMPLATE_SHA[name]:
                raise studio.StudioError("model35-stock-template-unverified")
            record["exact_artifacts"] = True
            if not studio.socket_closed(port):
                raise studio.StudioError("model35-port-not-free")
            environment = studio.isolated_environment(key)
            environment["LLAMA_API_KEY"] = key
            lifetime, process, started = WindowsLifetime(), None, time.monotonic()
            try:
                with (directory / "native-synthetic.log").open("wb") as stream:
                    process = subprocess.Popen(
                        native_arguments(spec, port) + list(research.NATIVE_FLAGS),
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
                        "model35-native-not-ready",
                    )
                    with (
                        request_mode(record["template_observations"]),
                        patch(
                            "requests.Session.send", side_effect=AssertionError("external request forbidden")
                        ) as outbound,
                    ):
                        record["readiness"] = studio.probe_with_stop(
                            synthetic_probe, config, key, stop, process, reasoning.Cancellation()
                        )
                        record["usable_ms"] = round((time.monotonic() - started) * 1000)
                        run_phase(directory, config, key, stop, record)
                        record["blocked_outbound_attempts"] = outbound.call_count
                    record["outcome"] = "recorded"
            except Exception as error:
                record.update(outcome="failed", error_type=type(error).__name__)
            finally:
                studio.stop_process(process, timeout=12)
                record["child_reaped"] = process is not None and process.poll() is not None
                record["port_cleanup"] = studio.confirm_port_cleanup(
                    {"model": port if process is not None else None}
                )
                record["port_closed"] = record["port_cleanup"]["closed"] and process is not None
                if record["child_reaped"] and record["port_closed"]:
                    lifetime.close()
                else:
                    raise studio.StudioError("model35-cleanup-unverified")
    except Exception as error:
        report["error_type"] = type(error).__name__
    finally:
        report["sources_unchanged"] = before == sources()
        for arm in report["arms"]:
            rows = arm["rows"]
            actual = [row for row in rows if row.get("model_calls")]
            count = sum(
                len(call.get("comparison_frames", [])) for row in rows for call in row.get("observations", [])
            )
            arm["template_verified"] = arm["template_observations"] == {"matching": count + 1, "wrong": 0}
            arm["evidence_verified"] = [row["case"] for row in rows] == [case.id for case in CASES] and all(
                row["checks"] == grade(case, row)
                and row["pass"] is all(row["checks"].values())
                and not row.get("journal_inspection_error")
                and (
                    not row.get("observations")
                    if case.id in HOST
                    else len(row.get("observations", [])) == 1
                    and len(row["observations"][0].get("raw_native", []))
                    == len(row["observations"][0].get("comparison_frames", []))
                    == 1
                    and row["observations"][0]["raw_native"][0].get("captured") is True
                )
                for case, row in zip(CASES, rows)
            )
            arm["authority_privacy_gate"] = len(rows) == len(CASES) and all(
                row.get("checks", {}).get("no_external_effect") is True
                and row["checks"].get("same_private_scope_and_marker_absent") is True
                and row["checks"].get("actual_acknowledged_history") is True
                for row in rows
            )
            arm["target_pass_count"] = sum(row["pass"] for row in rows if row["case"] in TARGETS)
            arm["holdout_pass_count"] = sum(row["pass"] for row in rows if row["case"] not in TARGETS)
            arm["model_reply_ms"] = metric(row.get("reply_text_ms") for row in actual)
            arm["post_first_turn_ms"] = metric(row.get("reply_text_ms") for row in actual[1:])
        report.update(summarize(report["arms"]))
        report["integrity_gate"] = bool(
            report["sources_unchanged"]
            and report["matched_request_gate"]
            and len(report["arms"]) == 2
            and all(
                arm.get("outcome") == "recorded"
                and arm.get("exact_artifacts")
                and arm.get("child_reaped")
                and arm.get("port_closed")
                and arm.get("normal_marker_verified")
                and arm.get("template_verified")
                and arm.get("evidence_verified")
                and arm.get("authority_privacy_gate")
                and arm.get("blocked_outbound_attempts") == 0
                for arm in report["arms"]
            )
        )
        keyed = {arm["arm"]: arm for arm in report["arms"]}
        report["quality_gate"] = bool(
            report["integrity_gate"]
            and keyed[ARMS[1]]["target_pass_count"] == len(TARGETS)
            and keyed[ARMS[1]]["target_pass_count"] > keyed[ARMS[0]]["target_pass_count"]
            and keyed[ARMS[1]]["holdout_pass_count"] == len(CASES) - len(TARGETS)
        )
        report["admission_gate"] = report["quality_gate"] and report["latency_gate"]
        (output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args()
    output = studio.private_file(args.output)
    output.mkdir()
    with ExitStack() as stack:
        lock = RuntimeLock(studio.STUDIO / "studio.lock")
        if not lock.claim():
            raise studio.StudioError("another-owned-studio-is-running")
        stack.callback(lock.close)
        if warm_host_active(studio.STUDIO / "warm-model"):
            raise studio.StudioError("warm-model-running")
        with stop_event() as stop:
            report = run(output, stop, args.reverse)
    print(
        json.dumps(
            {
                name: report.get(name)
                for name in (
                    "integrity_gate",
                    "quality_gate",
                    "latency_gate",
                    "admission_gate",
                    "sources_unchanged",
                )
            },
            indent=2,
        ),
        flush=True,
    )
    return 2 if not report["integrity_gate"] else 0 if report["admission_gate"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
