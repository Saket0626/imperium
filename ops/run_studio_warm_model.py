"""Explicit bounded local Qwen host, no account, carrier or provider worker.

Start independently before opening a private Studio with an opted-in lease.
The current foreground wrapper owns the pinned native process, and stopping
or crashing this wrapper never leaves an adopted process to another launch.
"""

from __future__ import annotations

import argparse
from contextlib import suppress
import json
from pathlib import Path
import secrets
import sys
import threading
import time
from uuid import uuid4
from typing import Any

import run_shared_voice_studio as shared

from imperium.pilot.lifecycle import stop_event
from imperium.pilot.model_readiness import synthetic_probe
from imperium.pilot.model_runtime import (
    WindowsLifetime,
    _launch_native,
    _stop_native,
    _verify_file,
    model_health,
    read_model_runtime,
)
from imperium.pilot.reasoning import Cancellation
from imperium.pilot.studio_warm_model import (
    MAX_HOST_MINUTES,
    WarmBroker,
    WarmModelError,
    _read,
    _safe_existing,
    erase_native_slot,
    recipe_fingerprint,
    request_host_stop,
    warm_host_active,
    warm_status,
)
from imperium.pilot.supervision import RuntimeLock


ROOT = shared.STUDIO / "warm-model"


def parser():
    cli = argparse.ArgumentParser(description="Keep one pinned Qwen warm for private local Studio joins")
    operation = cli.add_mutually_exclusive_group()
    operation.add_argument("--status", action="store_true")
    operation.add_argument("--stop", action="store_true")
    cli.add_argument("--minutes", type=int, default=120, choices=range(1, MAX_HOST_MINUTES + 1))
    cli.add_argument("--threads", type=int, default=6, choices=range(1, 17))
    cli.add_argument("--context-size", type=int, default=4096, choices=(2048, 4096, 8192))
    cli.add_argument("--device", choices=("cpu", "vulkan"), default="cpu")
    cli.add_argument("--report-file", type=Path)
    return cli


def _watch_stop(directory, instance, stop, finished, deadline):
    while not finished.wait(0.1):
        if time.monotonic() >= deadline or _read(directory / "stop.json") == {"instance": instance}:
            stop.set()
            return


def _ready_probe(config, key, broker, child, stop):
    """One full structured no-action proof for this exact owned process."""
    finished = threading.Event()

    def heartbeat():
        while not finished.wait(0.5):
            try:
                broker.publish("loading")
            except (OSError, WarmModelError):
                stop.set()
                return

    watcher = threading.Thread(target=heartbeat, daemon=True)
    watcher.start()
    try:
        return shared.probe_with_stop(synthetic_probe, config, key, stop, child, Cancellation())
    finally:
        finished.set()
        watcher.join(1)


def launch(args, stop, report):
    if sys.platform != "win32":
        raise WarmModelError("warm-model-requires-windows")
    ROOT.mkdir(parents=True, exist_ok=True)
    if not _safe_existing(ROOT) or not ROOT.resolve().is_relative_to(shared.PRIVATE.resolve()):
        raise WarmModelError("warm-model-private-state-unavailable")
    if (ROOT / "supervisor.lock").exists() and not _safe_existing(ROOT / "supervisor.lock"):
        raise WarmModelError("warm-model-private-state-unavailable")
    # Serialize warm startup against the existing Studio launcher. A cold
    # Studio must refuse while this model-only supervisor lock is held.
    studio_guard = RuntimeLock(shared.STUDIO / "studio.lock")
    host_guard = RuntimeLock(ROOT / "supervisor.lock")
    if not studio_guard.claim(timeout=0.25):
        raise WarmModelError("warm-model-studio-already-running")
    try:
        if not host_guard.claim(timeout=0.25):
            raise WarmModelError("warm-model-host-already-running")
    finally:
        studio_guard.close()
    started = time.monotonic()
    child = lifetime = broker = watcher = None
    directory = None
    slot_actions = None
    native_port = None
    finished = threading.Event()
    report.update(
        spend=0, provider_workers_started=0, provider_requests=0, ready=False, model_device=args.device
    )
    report["slot_reset_count"] = 0
    report["slot_reset_proofs"] = []
    try:
        instance = uuid4().hex
        directory = ROOT / instance
        directory.mkdir(exist_ok=False)
        deadline = started + args.minutes * 60
        expires = time.time() + args.minutes * 60
        watcher = threading.Thread(
            target=_watch_stop, args=(directory, instance, stop, finished, deadline), daemon=True
        )
        watcher.start()
        native_port = shared.ports(1)[0]
        if not shared.socket_closed(native_port):
            raise WarmModelError("warm-model-native-port-unavailable")
        key = secrets.token_urlsafe(36)
        environment = shared.isolated_environment(key)
        config = shared.model_configuration(
            directory / "model-state", native_port, args.threads, args.context_size, args.device
        )
        spec = read_model_runtime(config)
        if spec is None:
            raise WarmModelError("warm-model-recipe-invalid")
        config_path = directory / "model.json"
        config_path.write_text(json.dumps(config), encoding="utf-8")
        # b12428 gates even the erase route on a nonempty --slot-save-path.
        # The supervisor alone holds the native bearer; lease gateways never
        # expose save/restore/erase. This generated directory must stay empty.
        slot_actions = directory / "slot-actions"
        slot_actions.mkdir(exist_ok=False)

        def empty_slot_actions():
            return _safe_existing(slot_actions) and slot_actions.is_dir() and not any(slot_actions.iterdir())

        def healthy():
            return (
                child is not None
                and child.poll() is None
                and model_health(config, environment=environment)["ready"]
            )

        def alive():
            return child is not None and child.poll() is None

        def reset():
            proof: dict[str, Any] = {}
            if (
                not empty_slot_actions()
                or not erase_native_slot(config, key, stop=stop, alive=alive, evidence=proof)
                or not empty_slot_actions()
            ):
                return False
            report["slot_reset_count"] += 1
            report["slot_reset_proofs"] = (report["slot_reset_proofs"] + [proof])[-16:]
            return True

        recipe = recipe_fingerprint(config)
        broker = WarmBroker(
            ROOT,
            instance,
            recipe,
            expires,
            native_port,
            key,
            config["reasoning"]["model"],
            healthy=healthy,
            alive=alive,
            reset=reset,
        )
        broker.publish("loading")
        # Match model_runtime.run_model's pinned artifact verification. Reuse
        # its argument builder/owned native launch, adding only the required
        # empty slot-action directory for the private reset route.
        artifacts = [
            (spec["executable"], spec["executable_sha256"]),
            (spec["model_file"], spec["model_sha256"]),
        ]
        if "vulkan" in spec:
            artifacts.append(
                (Path(spec["executable"]).with_name("ggml-vulkan.dll"), spec["vulkan"]["backend_sha256"])
            )
        for path, digest in artifacts:
            if not _verify_file(path, digest, stop):
                return
        lifetime = WindowsLifetime()
        keep = {"SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PATH", "LOCALAPPDATA", "USERPROFILE"}
        native_environment = {name: value for name, value in environment.items() if name.upper() in keep}
        native_environment["LLAMA_API_KEY"] = key
        child = _launch_native(spec, native_port, native_environment, restore_directory=slot_actions)
        print(
            f"Starting the pinned local {args.device} model only. No account or provider context.", flush=True
        )
        transport_deadline = time.monotonic() + 180
        while not stop.is_set() and alive() and time.monotonic() < transport_deadline:
            broker.publish("loading")
            if healthy():
                break
            stop.wait(0.2)
        else:
            if stop.is_set():
                return
            raise WarmModelError("warm-model-not-ready")
        report["model_transport_ms"] = round((time.monotonic() - started) * 1000)
        probe_start = time.monotonic()
        try:
            report["model_probe"] = _ready_probe(config, key, broker, child, stop)
        except Exception:
            if stop.is_set():
                return
            raise WarmModelError("warm-model-inference-unverified") from None
        report["model_probe_ms"] = round((time.monotonic() - probe_start) * 1000)
        if stop.is_set():
            return
        if not reset():
            raise WarmModelError("warm-model-initial-reset-unverified")
        broker.publish("ready")
        report["ready"] = True
        report["initial_reset_verified"] = True
        report["launch_ms"] = round((time.monotonic() - started) * 1000)
        print("Local Qwen is warm. Open Studio with the same model recipe and its warm option.", flush=True)
        print("Stop explicitly with --stop or Ctrl+C. This host expires automatically.", flush=True)
        while not stop.wait(0.2):
            if not broker.tick():
                if not stop.is_set() and time.monotonic() < deadline and time.time() < expires:
                    raise WarmModelError("warm-model-lease-or-native-failure")
                break
    finally:
        finished.set()
        if watcher is not None:
            watcher.join(1)
        gateway_closed = True
        try:
            if broker is not None:
                gateway_closed = broker.retire(reset=False)
                broker.publish("unavailable")
        finally:
            _stop_native(child)
            native_closed = native_port is None or shared.socket_closed(native_port)
            child_reaped = child is None or child.poll() is not None
            report.update(
                native_port_closed=native_closed, child_reaped=child_reaped, gateway_closed=gateway_closed
            )
            empty_slot_state = slot_actions is None or (
                _safe_existing(slot_actions) and slot_actions.is_dir() and not any(slot_actions.iterdir())
            )
            report["slot_actions_directory_empty"] = empty_slot_state
            if slot_actions is not None and empty_slot_state:
                with suppress(OSError):
                    slot_actions.rmdir()
            if lifetime is not None and native_closed and child_reaped and gateway_closed:
                lifetime.close()
            if directory is not None and _safe_existing(directory):
                for filename in ("request.json", "release.json", "stop.json"):
                    with suppress(OSError):
                        (directory / filename).unlink(missing_ok=True)
            host_guard.close()
            if not native_closed or not child_reaped or not gateway_closed or not empty_slot_state:
                raise WarmModelError("warm-model-cleanup-unverified")


def main(argv=None):
    args = parser().parse_args(argv)
    report: dict[str, Any] = {"ready": False, "spend": 0}
    report_path = None
    try:
        if args.status:
            print(json.dumps(warm_status(ROOT), sort_keys=True))
            return 0
        if args.stop:
            if not warm_host_active(ROOT):
                print("Warm model is not running.")
                return 0
            if not request_host_stop(ROOT):
                raise WarmModelError("warm-model-stop-request-unavailable")
            deadline = time.monotonic() + 30
            while warm_host_active(ROOT) and time.monotonic() < deadline:
                time.sleep(0.15)
            if warm_host_active(ROOT):
                raise WarmModelError("warm-model-stop-unverified")
            print("Warm model supervisor stopped.")
            return 0
        if args.report_file:
            report_path = shared.private_file(args.report_file)
        with stop_event() as stop:
            launch(args, stop, report)
        report["outcome"] = "stopped"
        return 0
    except (WarmModelError, shared.StudioError, OSError, ValueError, RuntimeError) as exc:
        code = str(exc) if isinstance(exc, WarmModelError) else "warm-model-startup-or-runtime-failure"
        report["outcome"] = code
        print("Warm model stopped: " + code, file=sys.stderr, flush=True)
        return 2
    finally:
        if report_path is not None:
            with report_path.open("x", encoding="utf-8") as stream:
                json.dump(report, stream, indent=2)


if __name__ == "__main__":
    raise SystemExit(main())
