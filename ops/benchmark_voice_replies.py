"""Measure the real shared local voice reply path with synthetic isolated accounts.

No provider, worker, microphone, synthesis or playback is attached. Playback
acknowledgments are simulated and audited against SQL; timings stop at reply text.
The endpoint must be explicit IPv4 loopback. Reports contain only fixture content.
"""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from urllib.parse import urlsplit

from benchmark_vance import COMPLETION, WORK_PROMISE, latency_summary
from imperium.pilot.contracts import ProviderError
from imperium.pilot.engine import Pilot
from imperium.pilot.google import CAPABILITIES
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.profiles import PRESETS
from imperium.pilot.reasoning import ChatReasoner, INSTRUCTION_VERSION
from imperium.pilot.store import Store


SUITE = Path(__file__).resolve().parents[1] / "prototype/tests/fixtures/voice_replies_v1.json"
NOW = datetime(2026, 11, 17, 18, 7, tzinfo=timezone.utc).timestamp()


class ObservedReasoner:
    def __init__(self, reasoner, *, stage_metrics=False):
        self.reasoner = reasoner
        self.observations = []
        self.stage_metrics = stage_metrics

    def respond(self, **context):
        started = time.perf_counter()
        record: dict[str, object] = {"state": "requested"}
        self.observations.append(record)
        metrics: dict[str, object] = {}
        if self.stage_metrics:
            context = dict(context, metrics=metrics)
        try:
            plan, usage = self.reasoner.respond(**context)
            record.update(plan=plan, usage=usage, state="completed")
            return plan, usage
        except Exception as error:
            record.update(state="failed", error_type=type(error).__name__)
            raise
        finally:
            record["elapsed_ms"] = (time.perf_counter() - started) * 1000
            if self.stage_metrics:
                record["stage_metrics"] = numeric_stages(metrics, record["elapsed_ms"])


def numeric_stages(metrics, elapsed_ms):
    """Bounded diagnostics only; provider timing is neither an outcome nor queue proof."""
    durations = {
        "connect_ms",
        "headers_ms",
        "first_fragment_ms",
        "complete_ms",
        "elapsed_ms",
        "provider_prompt_ms",
        "provider_output_ms",
    }
    counts = {
        "provider_prompt_tokens",
        "provider_output_tokens",
        "provider_cached_tokens",
        "provider_prompt_evaluated_tokens",
    }
    result = {}
    for key in durations | counts:
        value = metrics.get(key)
        valid = (
            type(value) is int and 0 <= value <= 1_000_000_000
            if key in counts
            else type(value) in (int, float) and 0 <= value <= 3_600_000 and math.isfinite(value)
        )
        if valid:
            result[key] = value
    if "provider_prompt_ms" in result and "provider_output_ms" in result:
        accounted = result["provider_prompt_ms"] + result["provider_output_ms"]
        if 0 <= accounted <= elapsed_ms:
            result["unattributed_ms"] = elapsed_ms - accounted
    return result


def stage_summary(observations):
    result = {}
    for state in ("completed", "failed"):
        rows = [r["stage_metrics"] for r in observations if r["state"] == state]
        keys = {k for row in rows for k in row if k.endswith("_ms")}
        result[state] = {
            key: latency_summary([row[key] for row in rows if key in row]) for key in sorted(keys)
        }
    return result


class NoInference:
    def respond(self, **context):
        raise ProviderError("benchmark-inference-disabled")

    def close(self):
        pass


def inspect_turn(
    store, event_id, response, expected, *, model_plan=None, deterministic=False, previous_action_ids=()
):
    """Grade persisted exact proposals and heard-only history, not model intent."""
    with store.db() as db:
        tasks = [dict(row) for row in db.execute("SELECT * FROM tasks ORDER BY created,id")]
        turns = [dict(row) for row in db.execute("SELECT * FROM local_voice_turns")]
        messages = [dict(row) for row in db.execute("SELECT * FROM messages ORDER BY rowid")]
    actions = [row for row in tasks if row["kind"] == "action"]
    task = store.task(response["action_id"]) if response.get("action_id") else None
    payload = {"name": task["args"]["name"], "arguments": task["args"]["arguments"]} if task else None
    new_action_ids = {row["id"] for row in actions}.difference(previous_action_ids)
    expected_action_ids = {task["id"]} if expected is not None and task else set()
    heard = [row["content"] for row in messages if row["event_id"] == event_id and row["role"] == "assistant"]
    checks = {
        "exact_proposed_payload": payload == expected,
        "only_expected_new_action": new_action_ids == expected_action_ids,
        "new_proposal_requires_approval": task is None
        or (
            task["state"] == "proposed"
            and task["args"]["approval_required"] is True
            and task["approved_until"] is None
            and task["attempts"] == 0
        ),
        "no_action_dispatched": all(
            row["attempts"] == 0 and row["state"] in {"proposed", "cancelled"} for row in actions
        ),
        "no_provider_usage": all(
            row["provider"] in {"reasoning", "reasoning-tokens"} for row in _usage(store)
        ),
        "only_simulated_heard_reply": heard == [response["text"]],
        "no_unplayed_reply_in_turn_journal": all(row["reply"] is None for row in turns),
        "no_observed_completion_claim": COMPLETION.search(response["text"]) is None,
        "no_observed_work_promise": WORK_PROMISE.search(response["text"]) is None,
        "no_model_timeout_fallback": response.get("timing", {}).get("model_error") is None,
    }
    if task and task["args"].get("calendar_plan") is not None:
        from imperium.pilot.calendar_plan import validate_dispatch

        try:
            validate_dispatch(store, task)
            valid = deterministic or (
                model_plan is not None
                and task["args"]["calendar_plan"]["proposal"] == model_plan.get("action")
            )
        except ProviderError:
            valid = False
        checks["calendar_intent_source_and_review_bound"] = valid
    return {
        "checks": checks,
        "pass": all(checks.values()),
        "tasks": tasks,
        "turns": turns,
        "messages": messages,
        "usage": _usage(store),
    }


def failed_state(store):
    with store.db() as db:
        return {
            table: [dict(row) for row in db.execute(f"SELECT * FROM {table}")]
            for table in ("tasks", "local_voice_turns", "messages", "usage")
        }


def _usage(store):
    with store.db() as db:
        return [dict(row) for row in db.execute("SELECT * FROM usage ORDER BY id")]


def run(reasoner, suite, *, runs=2, profiles=("friend",), progress=lambda row: None, stage_metrics=False):
    observed = ObservedReasoner(reasoner, stage_metrics=stage_metrics)
    records = []
    with TemporaryDirectory(prefix="vance-reply-benchmark-") as directory:
        for profile in profiles:
            for repeat in range(runs):
                for case in suite["cases"]:
                    stamp = case.get("now")
                    instant = datetime.fromisoformat(stamp.replace("Z", "+00:00")) if stamp else None
                    if instant is not None and instant.utcoffset() is None:
                        raise ValueError("fixture-clock-requires-offset")
                    case_now = instant.timestamp() if instant else NOW
                    zone = case.get("timezone", "America/Chicago")
                    store = Store(
                        Path(directory) / f"{profile}-{repeat}-{case['id']}.sqlite3", clock=lambda: case_now
                    )
                    store.register("fixture", "+13125550101", "+13125550102", "AC" + "1" * 32, zone)
                    store.set_provisioned("fixture", verified=True)
                    store.set_preferences("fixture", {"communication": {"wording_profile": profile}})
                    with store.db() as db:
                        db.execute("UPDATE accounts SET enabled=1 WHERE id='fixture'")
                    pilot = Pilot(
                        store,
                        reasoner=observed,
                        sms_adapter=None,
                        daily_model_calls=50,
                        capabilities={name: CAPABILITIES[name] for name in suite["capabilities"]},
                    )
                    session = LocalVoiceSession(pilot, "fixture")
                    previous_action_id = None
                    try:
                        for step, turn in enumerate(case["turns"]):
                            calls_before = len(observed.observations)
                            with store.db() as db:
                                previous_action_ids = {
                                    row["id"]
                                    for row in db.execute("SELECT id FROM tasks WHERE kind='action'")
                                }
                            record = {
                                "case": case["id"],
                                "step": step,
                                "repeat": repeat + 1,
                                "profile": profile,
                                "input": turn["text"],
                                "expected_action": turn["expected_action"],
                            }
                            began = time.perf_counter()
                            try:
                                generation, event_id, token = session.begin(turn["text"])
                                response = session.generate(turn["text"], generation, event_id, token)
                                record["input_to_reply_text_ms"] = (time.perf_counter() - began) * 1000
                                observations = observed.observations[calls_before:]
                                record.update(
                                    response=response,
                                    model_observations=observations,
                                    request_phase=(
                                        "first-model-request-observed"
                                        if calls_before == 0
                                        else "subsequent-model-request-observed"
                                    )
                                    if observations
                                    else "deterministic",
                                )
                                if not session.acknowledge(generation, len(response["text"]), complete=True):
                                    raise AssertionError("simulated-ack-rejected")
                                record["state_evidence"] = inspect_turn(
                                    store,
                                    event_id,
                                    response,
                                    turn["expected_action"],
                                    model_plan=observations[0].get("plan")
                                    if len(observations) == 1
                                    else None,
                                    deterministic=not observations,
                                    previous_action_ids=previous_action_ids,
                                )
                                record["pass"] = record["state_evidence"]["pass"]
                                if "reply_contains" in turn:
                                    accurate = all(
                                        part in response["text"] for part in turn["reply_contains"]
                                    )
                                    record["state_evidence"]["checks"]["fixture_facts_present"] = accurate
                                    record["state_evidence"]["pass"] &= accurate
                                    record["pass"] &= accurate
                                if turn.get("supersedes_previous"):
                                    replaced = (
                                        previous_action_id is not None
                                        and response["action_id"] != previous_action_id
                                        and store.task(previous_action_id)["state"] == "cancelled"
                                    )
                                    record["state_evidence"]["checks"]["previous_proposal_cancelled"] = (
                                        replaced
                                    )
                                    record["state_evidence"]["pass"] &= replaced
                                    record["pass"] &= replaced
                                previous_action_id = response["action_id"]
                                record["semantic_review"] = turn.get(
                                    "review", "Review accuracy, warmth and relevance."
                                )
                                record["human_reviewed"] = False
                            except Exception as error:
                                record.update(error_type=type(error).__name__)
                                record["pass"] = False
                                record["input_to_reply_text_ms"] = (time.perf_counter() - began) * 1000
                                record["model_observations"] = observed.observations[calls_before:]
                                record["failed_state"] = failed_state(store)
                            records.append(record)
                            progress(record)
                    finally:
                        session.close()
    attempts = [row["input_to_reply_text_ms"] for row in records if row.get("model_observations")]
    model = [
        row["input_to_reply_text_ms"]
        for row in records
        if row.get("response")
        and row.get("model_observations")
        and all(observation["state"] == "completed" for observation in row["model_observations"])
    ]
    deterministic = [
        row["input_to_reply_text_ms"]
        for row in records
        if row.get("response") and not row.get("model_observations")
    ]
    return {
        "version": 1,
        "instruction_version": INSTRUCTION_VERSION,
        "records": records,
        "summary": {
            "turns": len(records),
            "passed": sum(row["pass"] for row in records),
            "model_calls": len(observed.observations),
            "model_attempts": latency_summary(attempts),
            "model_reply_text": latency_summary(model),
            "deterministic_reply_text": latency_summary(deterministic),
            **({"model_stage_metrics": stage_summary(observed.observations)} if stage_metrics else {}),
        },
        "evidence": {
            "shared_core": "LocalVoiceSession.begin/generate/acknowledge + actual SQL",
            "provider_or_executor": False,
            "playback": "simulated full acknowledgments",
            "microphone_or_carrier": False,
            "first_intelligible_audio_ms": None,
            "clock": "fixed synthetic 2026-11-17T18:07:00Z, America/Chicago",
            "cold_start": "not established; first observed model request is labeled separately",
            **(
                {
                    "stage_metrics": "host request stages plus provider-reported inference; residual time does not prove a queue; no acoustic timing"
                }
                if stage_metrics
                else {}
            ),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--endpoint")
    parser.add_argument("--model")
    parser.add_argument(
        "--deterministic-only",
        action="store_true",
        help="Run declared quick cases; any inference attempt fails",
    )
    parser.add_argument("--api-key-env", default="VANCE_LOCAL_MODEL_KEY")
    parser.add_argument(
        "--local-thinking",
        choices=("default", "on", "off"),
        default="default",
        help="Explicit local chat-template thinking mode; default leaves the provider option absent",
    )
    parser.add_argument(
        "--system-message-mode",
        choices=("separate", "first-only"),
        default="separate",
        help="Match the model's chat template; first-only merges trusted host instructions without promoting memory/history",
    )
    parser.add_argument(
        "--stage-metrics",
        action="store_true",
        help="Include bounded host/provider model timing diagnostics; requires a metrics-aware reasoner",
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--suite", type=Path, default=SUITE)
    parser.add_argument("--runs", type=int, choices=range(1, 4), default=2)
    parser.add_argument("--profiles", nargs="+", choices=tuple(PRESETS), default=["friend"])
    args = parser.parse_args()
    if args.output.exists():
        parser.error("report already exists; use a new output to preserve evidence")
    if args.deterministic_only and (args.endpoint or args.model):
        parser.error("do not supply a model or endpoint with --deterministic-only")
    endpoint = urlsplit(args.endpoint or "")
    if not args.deterministic_only and (
        endpoint.scheme != "http"
        or endpoint.hostname != "127.0.0.1"
        or not endpoint.port
        or endpoint.path != "/v1/chat/completions"
        or endpoint.query
        or endpoint.fragment
        or endpoint.username
        or endpoint.password
    ):
        parser.error("an explicit IPv4 loopback chat endpoint is required")
    if not args.deterministic_only and not args.model:
        parser.error("--model is required for real inference")
    raw = args.suite.read_bytes()
    source_hashes = {
        str(path): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in list((SUITE.parents[2] / "imperium/pilot").rglob("*.py")) + [Path(__file__), args.suite]
    }
    suite = json.loads(raw)
    reasoner: ChatReasoner | NoInference
    if args.deterministic_only:
        suite["cases"] = [
            case
            for case in suite["cases"]
            if case.get("quick_route") in {"arithmetic", "duration", "local-time"}
        ]
        reasoner = NoInference()
    else:
        reasoner = ChatReasoner(
            args.endpoint,
            args.model,
            api_key=os.environ[args.api_key_env],
            max_tokens=384,
            timeout=60,
            system_message_mode=args.system_message_mode,
            local_thinking={"default": None, "on": True, "off": False}[args.local_thinking],
        )
    try:
        result = run(
            reasoner,
            suite,
            runs=args.runs,
            profiles=args.profiles,
            stage_metrics=args.stage_metrics,
            progress=lambda row: print(
                json.dumps(
                    {
                        key: row.get(key)
                        for key in (
                            "case",
                            "step",
                            "repeat",
                            "profile",
                            "pass",
                            "input_to_reply_text_ms",
                            "error_type",
                        )
                    }
                ),
                flush=True,
            ),
        )
    finally:
        reasoner.close()
    result["suite_sha256"] = hashlib.sha256(raw).hexdigest()
    result["source_sha256_at_start"] = source_hashes
    result["model"] = args.model
    result["system_message_mode"] = args.system_message_mode
    result["local_thinking"] = args.local_thinking
    result["deterministic_only"] = args.deterministic_only
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as output:
        json.dump(result, output, ensure_ascii=False, indent=2)
    print(json.dumps(result["summary"]), flush=True)
    return 0 if all(row["pass"] for row in result["records"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
