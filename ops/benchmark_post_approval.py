"""Compare CPU and Vulkan on the same signed post-approval text threads."""

import argparse
import json
from math import ceil
from pathlib import Path
from statistics import median
from types import SimpleNamespace
import time
from typing import Any

from benchmark_model_restart import PRIVATE, owned_model, sha256, slot_request
from imperium.pilot import contacts
from imperium.pilot.contracts import ProviderError
from imperium.pilot.model_readiness import startup_capabilities, synthetic_probe
from imperium.pilot.model_runtime import read_model_runtime
from imperium.pilot.model_startup_cache import MAX_SLOT_BYTES, SLOT_FILE, cache_binding
from imperium.pilot.reasoning import Cancellation, ChatReasoner, INSTRUCTION_VERSION
from test_pilot_rbm import RbmTests


def load_seed(directory, *, vulkan):
    directory = directory.resolve(strict=True)
    if not directory.is_relative_to(PRIVATE):
        raise ValueError("Use an isolated benchmark seed under .vance")
    report = json.loads((directory / "report.json").read_text(encoding="utf-8"))
    runtime = report["fixture_runtime"]
    # The saved recipe excludes the process endpoint. owned_model sets it after choosing a port.
    reasoning = runtime["reasoning"] | {"endpoint": "http://127.0.0.1:1/v1/chat/completions"}
    spec = read_model_runtime(runtime | {"reasoning": reasoning})
    snapshot = directory / "synthetic-slot" / SLOT_FILE
    if (
        spec is None
        or ("vulkan" in spec) != vulkan
        or report["mode"] != "prepare-cache"
        or not report["verified_immutable_seed"]
        or report["startup_cache"]["binding"] != cache_binding(runtime, spec)
        or not 0 < snapshot.stat().st_size == report["slot"]["bytes"] <= MAX_SLOT_BYTES
        or sha256(snapshot) != report["startup_cache"]["sha256"]
    ):
        raise ValueError("Startup snapshot does not match this pinned runtime")
    executable = Path(spec["executable"])
    if (
        sha256(executable) != spec["executable_sha256"]
        or sha256(Path(spec["model_file"])) != spec["model_sha256"]
    ):
        raise ValueError("Local model or launcher hash mismatch")
    if vulkan and sha256(executable.with_name("ggml-vulkan.dll")) != spec["vulkan"]["backend_sha256"]:
        raise ValueError("Vulkan backend hash mismatch")
    return runtime, snapshot, report["slot"]


def comparable_recipe(runtime):
    """Both devices must use the same weights, launcher version, tools and inference settings."""
    recipe = runtime["reasoning"].copy()
    recipe["local_runtime"] = {
        key: value for key, value in recipe["local_runtime"].items() if key not in {"vulkan", "executable"}
    }
    return recipe, startup_capabilities(runtime)


def signed_thread(client, catalog, profile, evidence):
    fixture = RbmTests()
    fixture.setUp()
    calls, turns = evidence["model_calls"], evidence["turns"]
    first, second = "alex.chen@example.test", "alex.rivera@example.test"
    configured_contacts = profile == "butler"
    fields = {"to": second, "subject": "Arrival", "body": "I will be ten minutes late."}

    def observe(**context):
        metrics: dict[str, object] = {}
        plan, usage = client.respond(**context, metrics=metrics)
        calls.append({"plan": plan, "usage": usage, "metrics": metrics})
        return plan, usage

    def turn(event, text):
        fixture.now += 3
        started = time.perf_counter()
        before = len(fixture.requests)
        call_count = len(calls)
        assert fixture.incoming(event, text) == "accepted"
        fixture.drain()
        delivered = fixture.requests[before:]
        for operation, _ in delivered:
            assert fixture.delivery(operation) == "reconciled"
        elapsed = time.perf_counter() - started
        reply = " ".join(body for _, body in delivered)
        turns.append(
            {"event": event, "seconds": elapsed, "reply": reply, "model_calls": len(calls) - call_count}
        )
        return reply, delivered

    try:
        fixture.pilot.reasoner = SimpleNamespace(respond=observe)
        fixture.pilot.stable_model_catalog = True
        assert list(fixture.pilot.reasoning_context("owner")["catalog_capabilities"]) == list(catalog)
        turn("style", "style " + profile)
        if configured_contacts:
            contacts.save(fixture.store, "owner", "Alex Chen", first)
            contacts.save(fixture.store, "owner", "Alex Rivera", second)
        turn("remember", f"Remember contacts: Alex Chen: {first}; Alex Rivera: {second}")
        request = (
            "Could you write Alex an email" if configured_contacts else "Write an email to Alex"
        ) + ' with subject "Arrival" and body "I will be ten minutes late."'
        question, _ = turn("ambiguous", request)
        assert "Alex" in question and "?" in question and first not in question and second not in question
        assert not calls and not fixture.http.calls

        _, review = turn("specific", "Alex Rivera" if configured_contacts else second)
        action_id = fixture.store.task(review[-1][0])["sms_review_action"]
        proposal = fixture.store.task(action_id)
        assert proposal["state"] == "proposed" and proposal["args"]["arguments"] == fields
        assert not calls and not fixture.http.calls
        approval = f"APPROVE {action_id}"
        turn("approval", approval)
        assert not calls and fixture.incoming("approval", approval) == "duplicate"
        fixture.drain()
        assert fixture.http.send_count == 1 and fixture.store.task(action_id)["state"] == "verified"
        sent = fixture.http.parsed("sent1")
        evidence["sent"] = {
            "to": str(sent["To"]),
            "subject": str(sent["Subject"]),
            "body": sent.get_content().rstrip("\r\n"),
        }
        assert evidence["sent"] == fields

        provider_calls = len(fixture.http.calls)
        ordinary, _ = turn("ordinary", "How many sides does a hexagon have?")
        assert len(calls) == 1 and calls[-1]["plan"]["action"] is None
        assert "six sides" in ordinary.lower() or "6 sides" in ordinary.lower()
        recall, _ = turn("recall", "What subject did you put on that email draft?")
        assert len(calls) == 2 and calls[-1]["plan"]["action"] is None and "arrival" in recall.lower()
        if configured_contacts:
            status, _ = turn("status", "Has that email gone out?")
            assert len(calls) == 3
            lookup = calls[-1]["plan"]["action"]
            assert lookup is not None and lookup["name"] == "task.status"
            assert "Sent folder" in status and "recipient delivery is unconfirmed" in status
        assert len(fixture.http.calls) == provider_calls and not fixture.sms_attempts
        with fixture.store.read_db() as db:
            actions = db.execute("SELECT id,state FROM tasks WHERE kind='action'").fetchall()
        assert [tuple(row) for row in actions] == [(action_id, "verified")]
        evidence["send_count"] = fixture.http.send_count
        evidence["passed"] = True
    finally:
        fixture.doCleanups()


def run_device(output, case, seed):
    runtime, snapshot, slot = seed
    with owned_model(output, snapshot.parent, case, runtime=runtime) as (config, port, key, started):
        status, receipt = slot_request(port, key, "restore")
        assert status == 200 and receipt["n_restored"] == slot["tokens"]
        case["canary"] = synthetic_probe(config, key, Cancellation())
        assert case["canary"]["cached_tokens"] > 0
        case["launch_to_validated_seconds"] = time.perf_counter() - started
        reasoning = config["reasoning"]
        client = ChatReasoner(
            reasoning["endpoint"],
            reasoning["model"],
            api_key=key,
            timeout=reasoning.get("timeout_seconds", 60),
            max_tokens=reasoning.get("max_tokens", 384),
            system_message_mode=reasoning.get("system_message_mode", "separate"),
            local_thinking=reasoning.get("local_thinking"),
        )
        try:
            for profile in ("friend", "butler"):
                evidence: dict[str, Any] = {"profile": profile, "turns": [], "model_calls": []}
                case["threads"].append(evidence)
                signed_thread(client, startup_capabilities(config), profile, evidence)
                print(
                    f"{case['name']} {profile}: exact review, send, recall and conversation checked",
                    flush=True,
                )
        finally:
            client.close()


def summarize(cases):
    summary = {}
    for device in ("cpu", "vulkan"):
        selected = [case for case in cases if case["device"] == device]
        cohorts: dict[str, list[float]] = {"ordinary": [], "recall": [], "status": []}
        for case in selected:
            for thread in case["threads"]:
                if thread.get("passed"):
                    for turn in thread["turns"]:
                        if turn["event"] in cohorts:
                            cohorts[turn["event"]].append(turn["seconds"])
        summary[device] = {
            name: {
                "n": len(samples),
                "median_s": median(samples),
                "p95_s": sorted(samples)[ceil(0.95 * len(samples)) - 1],
            }
            for name, samples in cohorts.items()
            if samples
        }
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New directory inside .vance")
    parser.add_argument("--cpu-seed", type=Path, required=True)
    parser.add_argument("--vulkan-seed", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.parent != PRIVATE:
        parser.error("Use a new directory directly inside .vance")
    seeds = {
        "cpu": load_seed(args.cpu_seed, vulkan=False),
        "vulkan": load_seed(args.vulkan_seed, vulkan=True),
    }
    if comparable_recipe(seeds["cpu"][0]) != comparable_recipe(seeds["vulkan"][0]):
        parser.error("The two seeds must use the same model, launcher, catalog and inference settings")
    output.mkdir()
    cases: list[dict[str, Any]] = []
    report = {
        "instructions": INSTRUCTION_VERSION,
        "cases": cases,
        "spent_usd": 0,
        "live_provider_requests": 0,
    }
    for index, device in enumerate(("cpu", "vulkan", "vulkan", "cpu"), 1):
        case: dict[str, Any] = {
            "name": f"{index}-{device}",
            "device": device,
            "threads": [],
            "prefill_threads": None,
        }
        cases.append(case)
        try:
            run_device(output, case, seeds[device])
        except (AssertionError, OSError, ProviderError, ValueError, RuntimeError) as error:
            case["failed"] = type(error).__name__
            if isinstance(error, ProviderError):
                case["error_code"] = error.code
            print(f"{case['name']}: {type(error).__name__}", flush=True)
        finally:
            report["summary"] = summarize(cases)
            (output / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    for _, snapshot, metadata in seeds.values():
        assert sha256(snapshot) == metadata["sha256"]
    if any(case.get("failed") or not case.get("port_closed") for case in cases):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
