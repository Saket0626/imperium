"""A foreground supervisor; Windows Task Scheduler owns its background lifetime.

Control uses a held file lock and per-run stop requests, never saved PIDs. Child
Popen handles remain the sole authority for emergency termination. State and
rotated events contain lifecycle metadata only, never provider output or keys.
"""

from collections import deque
import errno
import http.client
import json
import logging
from logging.handlers import RotatingFileHandler
import os
import secrets
from pathlib import Path
import subprocess
import sys
import time
import uuid

from .config import read_config
from .lifecycle import CHILD_EXIT_SECONDS, stop_event


class RuntimeLock:
    def __init__(self, path):
        self.path, self.stream = Path(path), None

    def acquire(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        stream = self.path.open("a+b")
        try:
            if stream.seek(0, 2) == 0:
                stream.write(b"0")
                stream.flush()
            stream.seek(0)
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            stream.close()
            if exc.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                return False
            raise
        self.stream = stream
        return True

    def close(self):
        if self.stream is not None:
            self.stream.close()
            self.stream = None

    def claim(self, *, timeout=1):
        """Allow a status probe to release its brief, non-owning lock."""
        deadline = time.monotonic() + timeout
        while not self.acquire():
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.025)
        return True


def lock_held(path):
    lock = RuntimeLock(path)
    try:
        return not lock.acquire()
    finally:
        lock.close()


def python_child():
    executable, environment = sys.executable, os.environ.copy()
    if sys.platform == "win32" and sys.executable != sys._base_executable:
        # Match CPython multiprocessing.popen_spawn_win32: avoid the venv
        # redirector so the owned Popen handle is the actual interpreter.
        executable = sys._base_executable
        environment["__PYVENV_LAUNCHER__"] = sys.executable
    return executable, environment


def runtime_directory(config):
    return Path(config["state_directory"]) / "runtime"


def _read(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(path, value):
    temporary = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        temporary.write_text(json.dumps(value, sort_keys=True), encoding="utf-8")
        # Windows readers briefly deny replacement unless their handle includes
        # FILE_SHARE_DELETE. Retry this bounded sharing window, not other errors.
        for attempt in range(21):
            try:
                temporary.replace(path)
                break
            except PermissionError as exc:
                if os.name != "nt" or exc.winerror not in (5, 32) or attempt == 20:
                    raise
                time.sleep(0.05)
    finally:
        temporary.unlink(missing_ok=True)


def runtime_status(directory):
    directory = Path(directory)
    lock = RuntimeLock(directory / "supervisor.lock")
    inactive = lock.acquire()
    try:
        result = _read(directory / "status.json")
        result["active"] = not inactive
        result["services_active"] = {
            name: lock_held(directory / (name + ".lock")) for name in ("web", "worker", "model")
        }
        if inactive:
            result["state"] = (
                "draining"
                if any(result["services_active"].values())
                else "stopped"
                if result.get("state") == "stopped"
                else "not-running"
            )
            result["ready"] = False
            for name, child in result.get("children", {}).items():
                child["running"] = None if result["services_active"].get(name) else False
        elif not 0 <= time.time() - result.get("updated_at", 0) < 5:
            result["state"], result["ready"] = "unresponsive", False
        return result
    finally:
        lock.close()


def stop_runtime(directory, *, timeout=90):
    directory = Path(directory)
    before = runtime_status(directory)
    if not before["active"] and not any(before["services_active"].values()):
        return {"stop_complete": True, **before}
    instance = before.get("instance")
    if before["active"] and not instance:
        return {"stop_complete": False, "reason": "runtime-starting", **before}
    if before["active"]:
        _write(directory / "stop.json", {"instance": instance})
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        current = runtime_status(directory)
        if not current["active"] and not any(current["services_active"].values()):
            return {"stop_complete": True, **current}
        if current["active"] and current.get("instance") != instance:
            return {"stop_complete": False, "reason": "runtime-replaced", **current}
        time.sleep(0.1)
    return {"stop_complete": False, "reason": "stop-timeout", **runtime_status(directory)}


def _health(port, instance):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=0.3)
    try:
        connection.request("GET", "/health")
        response = connection.getresponse()
        data = json.loads(response.read(16385))
        if isinstance(data, dict) and response.status == 200 and data.get("runtime_instance") == instance:
            worker = data.get("worker")
            return {
                "web": True,
                "worker_heartbeat_recent": isinstance(worker, dict) and worker.get("recent") is True,
                "worker_last_seen": worker.get("last_seen") if isinstance(worker, dict) else None,
            }
    except (OSError, ValueError, http.client.HTTPException):
        pass
    finally:
        connection.close()
    return {"web": False, "worker_heartbeat_recent": False, "worker_last_seen": None}


def supervise(config_path, *, port=8787):
    if not 1 <= port <= 65535:
        raise ValueError("runtime-port-invalid")
    config_path = str(Path(config_path).resolve())
    config = read_config(config_path)
    from .model_runtime import model_health, model_slot_idle, read_model_runtime

    managed_model = read_model_runtime(config) is not None
    directory = runtime_directory(config)
    model_environment = {}
    if managed_model:
        key_name = config["reasoning"]["api_key_env"]
        model_environment[key_name] = os.environ.get(key_name) or secrets.token_urlsafe(32)
    lock = RuntimeLock(directory / "supervisor.lock")
    if not lock.claim():
        raise ValueError("runtime-already-running")
    instance = uuid.uuid4().hex
    inference = None
    inference_snapshot = {"ready": False, "state": "waiting-for-transport", "attempts": 0}
    if managed_model:
        from .model_readiness import InferenceReadiness, synthetic_probe

        model_environment["VANCE_MANAGED_MODEL_INSTANCE"] = instance
        model_key = model_environment[config["reasoning"]["api_key_env"]]
        inference = InferenceReadiness(
            lambda token: synthetic_probe(config, model_key, token),
            slot_idle=lambda: model_slot_idle(config, environment=model_environment),
        )
        _write(directory / "model-ready.json", inference.proof(instance, model_key, inference_snapshot))
    handler = RotatingFileHandler(directory / "events.log", maxBytes=131072, backupCount=2, encoding="utf-8")
    logger = logging.Logger("vance-runtime")
    logger.addHandler(handler)
    roles = {
        name: {
            "process": None,
            "failures": deque(),
            "retry_at": 0.0,
            "restarts": 0,
            "last_exit": None,
            "failed": False,
            "forced_stop": False,
            "waiting_for_existing_service": False,
            "started_at": None,
        }
        for name in (("model", "web", "worker") if managed_model else ("web", "worker"))
    }
    status = {
        "instance": instance,
        "pid": os.getpid(),
        "port": port,
        "started_at": time.time(),
        "state": "starting",
        "ready": False,
        "children": {},
        "model_managed": managed_model,
        "providers": {
            "verification": "configuration-only; no provider requests",
            "sms_accounts_configured": len(config.get("twilio", {})) + len(config.get("bandwidth", {})),
            "google_client_configured": bool(config.get("google", {}).get("client_secrets_file")),
            "public_origin_configured": bool(config.get("public_base_url")),
            "live_acceptance": "unverified-by-runtime-health",
        },
        "readiness_scope": "web-worker-managed-model-inference" if managed_model else "web-worker-only",
    }

    def record(event, role=None, **fields):
        logger.info(json.dumps({"at": time.time(), "event": event, "role": role, **fields}))

    def publish():
        status["updated_at"] = time.time()
        status["children"] = {
            name: {
                "pid": item["process"].pid if item["process"] is not None else None,
                "running": item["process"] is not None and item["process"].poll() is None,
                "restarts": item["restarts"],
                "last_exit": item["last_exit"],
                "failed": item["failed"],
                "forced_stop": item["forced_stop"],
                "waiting_for_existing_service": item["waiting_for_existing_service"],
                "started_at": item["started_at"],
                "retry_in_seconds": max(0, round(item["retry_at"] - time.monotonic(), 1)),
            }
            for name, item in roles.items()
        }
        _write(directory / "status.json", status)

    try:
        publish()
        record("started")
        with stop_event() as stop:
            while not stop.is_set():
                if _read(directory / "stop.json").get("instance") == instance:
                    break
                now = time.monotonic()
                for name, item in roles.items():
                    process = item["process"]
                    if process is not None and process.poll() is not None:
                        item["last_exit"] = process.returncode
                        process.stdin.close()
                        item["process"] = None
                        while item["failures"] and now - item["failures"][0] > 300:
                            item["failures"].popleft()
                        item["failures"].append(now)
                        item["failed"] = len(item["failures"]) > 3
                        item["retry_at"] = now + min(30, 2 ** (len(item["failures"]) - 1))
                        record("exited", name, exit_code=process.returncode, retry=not item["failed"])
                    if item["process"] is None and not item["failed"] and now >= item["retry_at"]:
                        item["waiting_for_existing_service"] = lock_held(directory / (name + ".lock"))
                        if item["waiting_for_existing_service"]:
                            continue
                        arguments = (
                            [
                                "serve",
                                "--host",
                                "127.0.0.1",
                                "--port",
                                str(port),
                                "--runtime-instance",
                                instance,
                            ]
                            if name == "web"
                            else ["worker"]
                        )
                        if name == "model":
                            arguments = ["model-run"]
                        executable, environment = python_child()
                        environment.update(model_environment)
                        item["started_at"] = time.time()
                        item["process"] = subprocess.Popen(
                            [
                                executable,
                                "-m",
                                "imperium.pilot.cli",
                                "--config",
                                config_path,
                                *arguments,
                                "--supervised",
                            ],
                            stdin=subprocess.PIPE,
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                            close_fds=True,
                            env=environment,
                            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                        )
                        if item["last_exit"] is not None:
                            item["restarts"] += 1
                        record("child-started", name, pid=item["process"].pid)
                health = _health(port, instance)
                seen = health["worker_last_seen"]
                health["worker_heartbeat_current"] = (
                    type(seen) in (int, float)
                    and roles["worker"]["started_at"] is not None
                    and seen >= roles["worker"]["started_at"]
                )
                status["health"] = health
                if managed_model:
                    assert inference is not None
                    # Only probe when the owning wrapper is alive; the generated
                    # per-run key prevents accepting an unrelated local listener.
                    model_process = roles["model"]["process"]
                    transport = (
                        model_health(config, environment=model_environment)
                        if model_process is not None and model_process.poll() is None
                        else {"ready": False, "state": "wrapper-inactive"}
                    )
                    transport_ready = transport["ready"] is True
                    inference_snapshot = inference.tick(model_process, transport_ready)
                    _write(
                        directory / "model-ready.json",
                        inference.proof(instance, model_key, inference_snapshot),
                    )
                    health["model_transport"] = transport_ready
                    health["model_transport_state"] = transport["state"]
                    if "startup_cache" in transport:
                        health["model_startup_cache"] = transport["startup_cache"]
                    health["model_inference"] = inference_snapshot
                    health["model"] = transport_ready and inference_snapshot["ready"]
                else:
                    health["model"] = None
                status["ready"] = (
                    all(
                        item["process"] is not None and item["process"].poll() is None
                        for item in roles.values()
                    )
                    and all(
                        health[name]
                        for name in ("web", "worker_heartbeat_recent", "worker_heartbeat_current")
                    )
                    and (health["model"] is True if managed_model else True)
                )
                status["state"] = (
                    "running"
                    if status["ready"]
                    else "starting"
                    if managed_model
                    and inference_snapshot["state"]
                    in {"waiting-for-transport", "waiting-for-model-slot", "checking-inference"}
                    and not any(item["failed"] for item in roles.values())
                    else "degraded"
                )
                publish()
                stop.wait(0.5)
    finally:
        if inference is not None:
            inference.close()
            try:
                _write(
                    directory / "model-ready.json",
                    inference.proof(instance, model_key, {"ready": False, "state": "stopped"}),
                )
            except OSError:
                pass
        status["state"], status["ready"] = "stopping", False
        try:
            publish()
        finally:
            for item in roles.values():
                if item is not roles.get("model") and item["process"] is not None:
                    item["process"].stdin.close()
            deadline = time.monotonic() + CHILD_EXIT_SECONDS + 5
            # Preserve inference while web/worker finish accepted work.
            for name in [role for role in roles if role != "model"] + (["model"] if managed_model else []):
                item = roles[name]
                process = item["process"]
                if process is None:
                    continue
                if name == "model":
                    process.stdin.close()
                try:
                    process.wait(timeout=max(0, deadline - time.monotonic()))
                except subprocess.TimeoutExpired:
                    process.kill()  # Owned handle, never a PID loaded from a file.
                    process.wait(timeout=5)
                    item["forced_stop"] = True
                item["last_exit"] = process.returncode
                record("child-stopped", name, exit_code=process.returncode, forced=item["forced_stop"])
            status["state"] = "stopped"
            if managed_model:
                status.setdefault("health", {}).update(
                    model=False,
                    model_transport=False,
                    model_transport_state="stopped",
                    model_inference={"ready": False, "state": "stopped"},
                )
            try:
                publish()
                record("stopped")
            finally:
                handler.close()
                lock.close()
    return 0
