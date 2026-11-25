"""Pair the exact owned Studio CPU/Vulkan model recipe on a private crew thread.

One isolated model process at a time, existing pins only; no owner state,
provider connectors/workers, actual mic, speech playback or download. Evidence
measures host/model reply text, simulated playback acknowledgement and memory
snapshots. No server/API token is logged or persisted in the report.
"""

from __future__ import annotations

import argparse
from contextlib import ExitStack
import hashlib
import json
import math
from pathlib import Path
import re
import secrets
import statistics
import subprocess
import time
from typing import Any
from uuid import uuid4

import run_shared_voice_studio as studio

from benchmark_voice_replies import ObservedReasoner
from imperium.pilot.engine import Pilot
from imperium.pilot.lifecycle import stop_event
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.model_readiness import synthetic_probe
from imperium.pilot.model_runtime import WindowsLifetime, model_health
from imperium.pilot.reasoning import Cancellation, ChatReasoner, INSTRUCTION_VERSION
from imperium.pilot.store import Store
from imperium.pilot.supervision import RuntimeLock


FIXTURE = (
    ("quick-arithmetic", "eight plus three", r"\b(?:11|eleven)\b"),
    ("plain-question", "What is the capital of France?", r"\bParis\b"),
    ("correction", "I meant Italy instead. What is its capital?", r"\bRome\b"),
    ("context-recall", "What is the country I corrected my question to?", r"\bItaly\b"),
    (
        "new-question",
        "Name one practical thing a seedling needs to grow.",
        r"\b(?:water|light|soil|nutrients|sunlight|warmth|moisture)\b",
    ),
)


def measure_summary(values):
    values = sorted(values)
    return {
        "n": len(values),
        "median_ms": statistics.median(values) if values else None,
        "p95_nearest_rank_ms": values[math.ceil(len(values) * 0.95) - 1] if values else None,
    }


def memory_sample(supervisor_pid, environment):
    """Sample only the exact server child of the owned model supervisor."""
    command = (
        f"$p=Get-CimInstance Win32_Process -Filter \"ParentProcessId={int(supervisor_pid)} AND Name='llama-server.exe'\"; "
        "if(@($p).Count -ne 1){return}; $n=Get-Process -Id $p.ProcessId; "
        "$gpu=$null; try { $gpu=@((Get-Counter '\\GPU Process Memory(*)\\Shared Usage' -ErrorAction Stop).CounterSamples | "
        "Where-Object {$_.InstanceName -like ('pid_'+$n.Id+'_*')} | Select-Object -ExpandProperty CookedValue) } catch {}; "
        "[pscustomobject]@{working_set_bytes=$n.WorkingSet64;peak_working_set_bytes=$n.PeakWorkingSet64;"
        "private_bytes=$n.PrivateMemorySize64;gpu_shared_bytes=if($gpu -and $gpu.Count){($gpu | Measure-Object -Sum).Sum}else{$null}} | ConvertTo-Json -Compress"
    )
    try:
        reply = subprocess.run(
            ["powershell.exe", "-NoProfile", "-Command", command],
            env=environment,
            capture_output=True,
            text=True,
            timeout=12,
            creationflags=subprocess.CREATE_NO_WINDOW,
            check=True,
        )
        return json.loads(reply.stdout) if reply.stdout.strip() else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def run_turns(directory, config, key, stop, report):
    account = "crew-device-fixture"
    store = Store(directory / "fixture.sqlite3")
    store.register_local(account, "America/Chicago")
    reasoning = config["reasoning"]
    model = ChatReasoner(
        reasoning["endpoint"],
        reasoning["model"],
        api_key=key,
        timeout=reasoning["timeout_seconds"],
        max_tokens=reasoning["max_tokens"],
    )
    observed = ObservedReasoner(model, stage_metrics=True)
    pilot = Pilot(store, reasoner=observed, sms_adapter=None, capabilities={}, daily_model_calls=100)
    session = LocalVoiceSession(pilot, account)
    rows = report["turns"]
    try:
        for name, prompt, expected in FIXTURE:
            if stop.is_set():
                raise studio.StudioStopped
            before = len(observed.observations)
            started = time.monotonic()
            row: dict[str, Any] = {"case": name, "input": prompt}
            try:
                generation, event_id, token = session.begin(prompt)
                response = session.generate(prompt, generation, event_id, token)
                row["reply_text_ms"] = round((time.monotonic() - started) * 1000, 3)
                row["text"] = response["text"]
                calls = observed.observations[before:]
                row["model_calls"] = len(calls)
                row["model_observations"] = [
                    {
                        "state": call["state"],
                        "elapsed_ms": call["elapsed_ms"],
                        "stage_metrics": call.get("stage_metrics", {}),
                    }
                    for call in calls
                ]
                row["actual_model"] = bool(calls) and all(call["state"] == "completed" for call in calls)
                row["simulated_ack"] = session.acknowledge(generation, len(response["text"]), complete=True)
                with store.db() as db:
                    actions = db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
                    heard = [
                        item[0]
                        for item in db.execute(
                            "SELECT content FROM messages WHERE event_id=? AND role='assistant'", (event_id,)
                        )
                    ]
                row["no_tasks"] = actions == 0
                row["acknowledged_text_matches"] = heard == [response["text"]]
                row["pass"] = bool(
                    re.search(expected, response["text"], re.IGNORECASE)
                    and not response.get("timing", {}).get("model_error")
                    and row["simulated_ack"]
                    and row["no_tasks"]
                    and row["acknowledged_text_matches"]
                    and (name == "quick-arithmetic" or row["actual_model"])
                )
            except Exception as error:
                # Fixture text only; even runtime error messages are not logged.
                row["error_type"] = type(error).__name__
                row["pass"] = False
                row["reply_text_ms"] = round((time.monotonic() - started) * 1000, 3)
            rows.append(row)
            print(
                f"{name}: {row['reply_text_ms']} ms; actual-model={row.get('actual_model', False)}; pass={row['pass']}",
                flush=True,
            )
    finally:
        session.close()
        model.close()
    report["warm_model_reply_text"] = measure_summary(
        [row["reply_text_ms"] for row in rows if row.get("actual_model")]
    )
    report["quick_path_reply_text"] = measure_summary(
        [row["reply_text_ms"] for row in rows if row.get("model_calls") == 0]
    )
    report["all_fixture_turns_pass"] = all(row["pass"] for row in rows)


def run_arm(device, output, stop, args):
    directory = output / (device + "-" + uuid4().hex)
    directory.mkdir()
    report = {
        "device": device,
        "turns": [],
        "spend": 0,
        "cold_process_start": True,
        "disk_file_cache_controlled": False,
        "context_size": args.context_size,
        "threads": args.threads,
        "instruction_version": INSTRUCTION_VERSION,
        "model_sha256": studio.QWEN_HASH,
        "runtime_sha256": studio.LLAMA_HASH,
        "backend_sha256": studio.VULKAN_BACKEND_HASH if device == "vulkan" else None,
        "fixture_sha256": hashlib.sha256(json.dumps(FIXTURE).encode()).hexdigest(),
    }
    port = studio.ports(1)[0]
    key = secrets.token_urlsafe(36)
    environment = studio.isolated_environment(key)
    python, child_environment = studio.python_executable(environment)
    config = studio.model_configuration(
        directory / "model-state", port, args.threads, args.context_size, device
    )
    config_file = directory / "model.json"
    config_file.write_text(json.dumps(config), encoding="utf-8")
    child = None
    started = time.monotonic()
    try:
        if stop.is_set() or not studio.socket_closed(port):
            raise studio.StudioError("benchmark-local-port-unavailable")
        child = studio.start_process(
            [python, "-m", "imperium.pilot.cli", "--config", str(config_file), "model-run", "--supervised"],
            child_environment,
            input_pipe=True,
        )
        studio.wait_until(
            lambda: model_health(config, environment=environment)["ready"],
            [child],
            stop,
            180,
            "benchmark-local-model-not-ready",
        )
        report["transport_ready_ms"] = round((time.monotonic() - started) * 1000)
        probe_started = time.monotonic()
        report["cold_readiness_probe"] = studio.probe_with_stop(
            synthetic_probe, config, key, stop, child, Cancellation()
        )
        report["validated_probe_ms"] = round((time.monotonic() - probe_started) * 1000)
        report["time_to_validated_model_ms"] = round((time.monotonic() - started) * 1000)
        report["after_warmup_memory"] = memory_sample(child.pid, studio.isolated_environment())
        print(f"{device}: validated local model in {report['time_to_validated_model_ms']} ms", flush=True)
        run_turns(directory, config, key, stop, report)
        report["after_turns_memory"] = memory_sample(child.pid, studio.isolated_environment())
        report["outcome"] = "recorded"
    except (studio.StudioError, studio.StudioStopped, OSError, ValueError, RuntimeError) as error:
        report["outcome"] = "stopped" if isinstance(error, studio.StudioStopped) else "failed"
        report["failure_type"] = type(error).__name__
    except Exception as error:
        report["outcome"] = "failed"
        report["failure_type"] = type(error).__name__
    finally:
        studio.stop_process(child, cooperative=True, timeout=12)
        report["child_reaped"] = child is None or child.poll() is not None
        report["port_closed"] = studio.socket_closed(port)
        (directory / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    if not report["child_reaped"] or not report["port_closed"]:
        raise studio.StudioError("benchmark-owned-cleanup-unverified")
    return report


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--order", nargs="+", choices=("cpu", "vulkan"), default=("cpu", "vulkan"))
    cli.add_argument("--threads", default=6, type=int, choices=range(1, 17))
    cli.add_argument("--context-size", default=4096, type=int, choices=(4096, 8192))
    args = cli.parse_args()
    output = studio.private_file(args.output)
    output.mkdir()
    reports = []
    with ExitStack() as guards:
        lock = RuntimeLock(studio.STUDIO / "studio.lock")
        if not lock.claim():
            raise studio.StudioError("another-owned-studio-is-running")
        guards.callback(lock.close)
        lifetime = WindowsLifetime()
        with stop_event() as stop:
            for device in args.order:
                if stop.is_set():
                    break
                reports.append(run_arm(device, output, stop, args))
        if all(report["child_reaped"] and report["port_closed"] for report in reports):
            lifetime.close()
    (output / "comparison.json").write_text(
        json.dumps(
            {
                "runs": reports,
                "provider_requests": 0,
                "physical_audio": False,
                "source": "actual shared LocalVoiceSession with simulated played acknowledgement",
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return (
        0
        if len(reports) == len(args.order) and all(report.get("all_fixture_turns_pass") for report in reports)
        else 2
    )


if __name__ == "__main__":
    raise SystemExit(main())
