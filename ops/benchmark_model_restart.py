"""Measure a fresh model start against a sealed snapshot of the synthetic startup prompt."""

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import file_digest
import http.client
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import time

from imperium.pilot.model_readiness import synthetic_probe
from imperium.pilot.model_runtime import DEFAULT_BATCH_SIZE, model_health, model_slot_idle, read_model_runtime
from imperium.pilot.model_startup_cache import cache_binding
from imperium.pilot.reasoning import Cancellation, ChatReasoner
from imperium.pilot.store import utc
from test_pilot_rbm import RbmTests


PRIVATE = Path(".vance").resolve()
RUNTIME = PRIVATE / "assets/ollama-v0.40.16-cpu"
SERVER = RUNTIME / "lib/ollama/llama-server.exe"
MODEL = PRIVATE / "assets/models/Qwen_Qwen3-4B-Instruct-2507-Q4_K_M.gguf"
SERVER_SHA = "740af7a7897cc7848cc9d8ee58e91889c10341f364c437f9b62bf4e254b4e7ac"
MODEL_SHA = "2fde00ce69dd4899c70d020845e2638353015bba0fdf161b3eb965f2bca4464e"
SLOT_NAME = "startup.bin"


def sha256(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def verify_assets():
    manifest = json.loads((PRIVATE / "status-tool-runtime-extraction.json").read_text(encoding="utf-8"))
    if sha256(SERVER) != SERVER_SHA or sha256(MODEL) != MODEL_SHA:
        raise ValueError("Model or server pin mismatch")
    for item in manifest:
        path = (RUNTIME / item["name"]).resolve(strict=True)
        if not path.is_relative_to(RUNTIME) or sha256(path) != item["sha256"]:
            raise ValueError("Pinned runtime bundle mismatch")


def seal_slot(directory):
    sid = subprocess.check_output(
        [
            "powershell.exe",
            "-NoProfile",
            "-Command",
            "[System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value",
        ],
        text=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
        timeout=10,
    ).strip()
    subprocess.run(
        ["icacls.exe", str(directory), "/inheritance:r", "/grant:r", f"*{sid}:(OI)(CI)(RX)"],
        check=True,
        capture_output=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
        timeout=10,
    )


def slot_request(port, key, action, filename=SLOT_NAME):
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = "Bearer " + key
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        connection.request("POST", f"/slots/0?action={action}", json.dumps({"filename": filename}), headers)
        response = connection.getresponse()
        raw = response.read(4097)
        if len(raw) > 4096:
            raise ValueError("Oversized slot response")
        return response.status, json.loads(raw) if response.status == 200 else {}
    finally:
        connection.close()


@contextmanager
def owned_model(output, slot_directory, case):
    with socket.socket() as available:
        available.bind(("127.0.0.1", 0))
        port = available.getsockname()[1]
    key = secrets.token_urlsafe(36)
    keep = {"SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PATH", "LOCALAPPDATA", "USERPROFILE"}
    env = {name: value for name, value in os.environ.items() if name.upper() in keep}
    env["LLAMA_API_KEY"] = key
    config = {
        "reasoning": {
            "endpoint": f"http://127.0.0.1:{port}/v1/chat/completions",
            "model": "vance-local",
            "api_key_env": "VANCE_LOCAL_MODEL_KEY",
            "local_runtime": {
                "executable": str(SERVER),
                "model_file": str(MODEL),
                "executable_sha256": SERVER_SHA,
                "model_sha256": MODEL_SHA,
                "threads": 6,
                "context_size": 8192,
            },
        },
        "google": {"encryption_key_env": "VANCE_UNUSED_FIXTURE_KEY"},
    }
    command = [
        str(SERVER),
        "--model",
        str(MODEL),
        "--alias",
        "vance-local",
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "--offline",
        "--no-agent",
        "--no-webui",
        "--no-ui-mcp-proxy",
        "--no-models-autoload",
        "--ctx-size",
        "8192",
        "--threads",
        "6",
        "--n-gpu-layers",
        "0",
        "--parallel",
        "1",
        "--cache-ram",
        "0",
        "--slot-save-path",
        str(slot_directory),
    ]
    if case["prefill_threads"]:
        command += ["--threads-batch", str(case["prefill_threads"])]
    if (logical_batch := case.get("logical_batch")) is not None:
        command += ["--batch-size", str(logical_batch)]
        config["reasoning"]["local_runtime"]["batch_size"] = logical_batch
    with (output / f"{case['name']}-native.log").open("x", encoding="utf-8") as log:
        started = time.perf_counter()
        child = subprocess.Popen(
            command,
            env=env,
            cwd=SERVER.parent,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        try:
            probe_env = {"VANCE_LOCAL_MODEL_KEY": key}
            while time.perf_counter() - started < 45:
                if child.poll() is not None:
                    raise RuntimeError("Model exited before transport readiness")
                if model_health(config, environment=probe_env)["ready"]:
                    break
                time.sleep(0.25)
            else:
                raise RuntimeError("Transport did not become ready")
            case["load_seconds"] = time.perf_counter() - started
            yield config, port, key, started
        finally:
            if child.poll() is None:
                child.terminate()
            try:
                case["native_exit"] = child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                child.kill()
                case["native_exit"] = child.wait(timeout=10)
                case["forced_kill"] = True
            with socket.socket() as probe:
                case["port_closed"] = probe.connect_ex(("127.0.0.1", port)) != 0
            if not case["port_closed"]:
                raise RuntimeError("Owned model listener still present")


def fixture_calendar_followup(config, key):
    fixture = RbmTests()
    fixture.setUp()
    reasoner = ChatReasoner(
        config["reasoning"]["endpoint"], "vance-local", api_key=key, timeout=60, max_tokens=384
    )
    calls = []
    original = "Schedule Workshop prep tomorrow from 9 AM to 10 AM, no invitees."
    fixture.now = datetime(2026, 11, 19, 6, 0, 12, tzinfo=timezone.utc).timestamp()

    class ObservedReasoner:
        def respond(self, **context):
            metrics = {}
            plan, usage = reasoner.respond(**context, metrics=metrics)
            assert any(message["content"] == original for message in context["history"])
            calls.append({"metrics": metrics, "plan": plan, "usage": usage})
            return plan, usage

    try:
        fixture.pilot.stable_model_catalog = True
        fixture.pilot.reasoner = ObservedReasoner()
        assert fixture.incoming("date-conflict", original, sendTime=utc(fixture.now - 24)) == "accepted"
        fixture.drain()
        assert not calls and "Which exact calendar date" in fixture.requests[-1][1]
        fixture.now += 5
        assert fixture.incoming("exact-date", "Use November 19, 2026.") == "accepted"
        began = time.perf_counter()
        fixture.drain()
        outbox_seconds = time.perf_counter() - began
        review = fixture.requests[-1][0]
        action_id = fixture.store.task(review)["sms_review_action"]
        task = fixture.store.task(action_id)
        args = task["args"]["arguments"]
        start, end = "2026-11-19T09:00:00-06:00", "2026-11-19T10:00:00-06:00"
        assert task["state"] == "proposed" and len(calls) == 1
        assert args == {
            "attendees": [],
            "calendar_id": "primary",
            "end": end,
            "send_updates": "none",
            "start": start,
            "summary": "Workshop prep",
            "timezone": "America/Chicago",
        }
        assert fixture.http.create_count == 0 and fixture.delivery(review) == "reconciled"
        fixture.now += 2
        assert fixture.incoming("approved", "APPROVE " + action_id) == "accepted"
        fixture.drain()
        assert fixture.incoming("approved", "APPROVE " + action_id) == "duplicate"
        fixture.drain()
        final = fixture.store.task(action_id)
        assert final["state"] == "verified" and final["args"] == task["args"]
        assert fixture.http.create_count == 1 and not fixture.sms_attempts
        event = next(iter(fixture.http.events.values()))
        assert event["start"]["dateTime"] == start and event.get("attendees", []) == []
        return {"outbox_seconds": outbox_seconds, "calendar_writes": 1, "calls": calls}
    finally:
        reasoner.close()
        fixture.doCleanups()


def trial(
    output, report, name, *, create_seed=False, restore=False, prefill_threads=None, logical_batch=None
):
    case = {"name": name, "prefill_threads": prefill_threads, "logical_batch": logical_batch}
    report["trials"].append(case)
    directory = output / "synthetic-slot"
    seed = directory / SLOT_NAME
    try:
        with owned_model(output, directory, case) as (config, port, key, started):
            probe_env = {"VANCE_LOCAL_MODEL_KEY": key}
            assert model_slot_idle(config, environment=probe_env)
            if restore:
                unauthorized, _ = slot_request(port, None, "restore")
                case["unauthenticated_restore_status"] = unauthorized
                assert unauthorized == 401
                status, receipt = slot_request(port, key, "restore")
                assert status == 200 and receipt["n_restored"] == report["slot"]["tokens"]
                case["restore_receipt"] = receipt
            sent = time.perf_counter()
            case["canary"] = synthetic_probe(config, key, Cancellation())
            case["canary_seconds"] = time.perf_counter() - sent
            case["launch_to_validated_seconds"] = time.perf_counter() - started
            assert model_slot_idle(config, environment=probe_env)
            if create_seed:
                # The only permitted write follows the no-history/no-memory startup probe
                # and precedes construction of all account and connector fixtures.
                assert not seed.exists()
                status, receipt = slot_request(port, key, "save")
                size = seed.stat().st_size
                assert status == 200 and 0 < size <= 1024**3 and receipt["n_written"] == size
                report["slot"] = {"bytes": size, "tokens": receipt["n_saved"], "sha256": sha256(seed)}
                report["startup_cache"] = {
                    "sha256": report["slot"]["sha256"],
                    "binding": cache_binding(config, read_model_runtime(config)),
                }
            if restore:
                denied = [
                    slot_request(port, key, "save", filename)[0] for filename in (SLOT_NAME, "extra.bin")
                ]
                case["denied_save_statuses"] = denied
                assert all(status >= 400 for status in denied) and list(directory.iterdir()) == [seed]
            case["followup"] = fixture_calendar_followup(config, key)
        print(f"{name}: validated canary in {case['canary_seconds']:.3f}s", flush=True)
    except Exception as error:
        case["failure"] = {"type": type(error).__name__, "code": getattr(error, "code", None)}
        raise
    finally:
        (output / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "output", type=Path, help="New directory directly inside the ignored .vance directory"
    )
    parser.add_argument("--compare-prefill-threads", type=int, choices=range(1, 17))
    parser.add_argument(
        "--batch-size", type=int, metavar="TOKENS", help="Native logical decode batch size for every trial"
    )
    args = parser.parse_args()
    if args.batch_size is not None and not 1 <= args.batch_size <= DEFAULT_BATCH_SIZE:
        parser.error(f"--batch-size must be between 1 and {DEFAULT_BATCH_SIZE}")
    output = args.output.resolve()
    if os.name != "nt" or output.parent != PRIVATE:
        parser.error("This lab requires Windows and a fresh output directory directly inside .vance")
    verify_assets()
    output.mkdir()
    directory = output / "synthetic-slot"
    directory.mkdir()
    report = {"live_provider_requests": 0, "spent_usd": 0, "trials": []}
    trial(output, report, "cold", create_seed=True, logical_batch=args.batch_size)
    if args.compare_prefill_threads is not None:
        trial(
            output,
            report,
            "prefill",
            prefill_threads=args.compare_prefill_threads,
            logical_batch=args.batch_size,
        )
    seal_slot(directory)
    for number in (1, 2):
        trial(output, report, f"restored-{number}", restore=True, logical_batch=args.batch_size)
    assert sha256(directory / SLOT_NAME) == report["slot"]["sha256"]
    report["verified_immutable_seed"] = True
    (output / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
