"""Pinned, local-only llama.cpp process ownership and bounded readiness checks."""

import ctypes
from ctypes import wintypes
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import tempfile
import threading
from urllib.parse import urlsplit


DEFAULT_BATCH_SIZE = 2048


def read_model_runtime(config):
    reasoning = config.get("reasoning", {})
    value = reasoning.get("local_runtime")
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) - {
        "executable",
        "model_file",
        "executable_sha256",
        "model_sha256",
        "threads",
        "context_size",
        "batch_size",
        "vulkan",
        "startup_cache",
    }:
        raise ValueError("invalid-local-model-configuration")
    parts = urlsplit(reasoning.get("endpoint", ""))
    if (
        parts.scheme != "http"
        or parts.hostname != "127.0.0.1"
        or parts.username
        or parts.password
        or parts.path != "/v1/chat/completions"
        or parts.query
        or parts.fragment
        or not parts.port
    ):
        raise ValueError("local-model-requires-loopback-endpoint")
    alias = reasoning.get("model")
    if not isinstance(alias, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", alias):
        raise ValueError("invalid-local-model-alias")
    result = {"port": parts.port, "alias": alias}
    for name in ("executable", "model_file"):
        path = value.get(name)
        if not isinstance(path, str) or not Path(path).is_absolute():
            raise ValueError("local-model-requires-absolute-paths")
        result[name] = path
    for name in ("executable_sha256", "model_sha256"):
        digest = value.get(name)
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("local-model-requires-pinned-hashes")
        result[name] = digest
    for name, default, low, high in (("threads", 6, 1, 16), ("context_size", 8192, 2048, 8192)):
        number = value.get(name, default)
        if type(number) is not int or not low <= number <= high:
            raise ValueError("local-model-limit-invalid")
        result[name] = number
    if "batch_size" in value:
        batch_size = value["batch_size"]
        if type(batch_size) is not int or not 1 <= batch_size <= DEFAULT_BATCH_SIZE:
            raise ValueError("local-model-limit-invalid")
        result["batch_size"] = batch_size
    if "vulkan" in value:
        vulkan = value["vulkan"]
        if (
            type(vulkan) is not dict
            or set(vulkan) != {"device", "layers", "backend_sha256"}
            or type(vulkan["device"]) is not str
            or not re.fullmatch(r"Vulkan(?:0|[1-9][0-9]?)", vulkan["device"])
            or type(vulkan["layers"]) is not int
            or not 1 <= vulkan["layers"] <= 128
            or type(vulkan["backend_sha256"]) is not str
            or not re.fullmatch(r"[0-9a-f]{64}", vulkan["backend_sha256"])
        ):
            raise ValueError("local-model-vulkan-invalid")
        result["vulkan"] = {name: vulkan[name] for name in ("device", "layers", "backend_sha256")}
    env_name = reasoning.get("api_key_env")
    if env_name != "VANCE_LOCAL_MODEL_KEY":
        raise ValueError("local-model-key-environment-required")
    result["api_key_env"] = env_name
    if "startup_cache" in value:
        metadata = value["startup_cache"]
        if (
            type(metadata) is not dict
            or set(metadata) != {"sha256", "binding"}
            or any(
                type(field) is not str or not re.fullmatch(r"[0-9a-f]{64}", field)
                for field in metadata.values()
            )
            or not Path(config.get("state_directory", ".")).is_absolute()
        ):
            raise ValueError("invalid-model-startup-cache")
        result["startup_cache"] = metadata.copy()
    return result


def _key(spec, environment=None):
    value = (os.environ if environment is None else environment).get(spec["api_key_env"], "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{32,256}", value):
        raise ValueError("local-model-key-invalid")
    return value


def _environment(spec):
    # Native inference receives no Google/Twilio/other application credentials.
    keep = {"SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PATH", "LOCALAPPDATA", "USERPROFILE"}
    environment = {name: value for name, value in os.environ.items() if name.upper() in keep}
    environment["LLAMA_API_KEY"] = _key(spec)
    return environment


def model_health(config, *, environment=None):
    """Check transport identity and return only fixed diagnostic categories."""
    spec = read_model_runtime(config)
    if spec is None:
        return {"configured": False, "ready": False, "state": "unconfigured"}

    startup_cache = None

    def outcome(state):
        result = {"configured": True, "ready": state == "ready", "state": state}
        if startup_cache is not None:
            result["startup_cache"] = startup_cache
        return result

    try:
        key = _key(spec, environment)
    except ValueError:
        return outcome("key-unavailable")
    for stage, path in (("health", "/health"), ("models", "/v1/models")):
        connection = http.client.HTTPConnection("127.0.0.1", spec["port"], timeout=0.15)
        try:
            connection.request("GET", path, headers={"Authorization": "Bearer " + key})
            response = connection.getresponse()
            if response.status in (401, 403):
                return outcome(f"{stage}-authorization-rejected")
            if response.status == 503:
                return outcome(f"{stage}-unavailable")
            if response.status != 200:
                return outcome(f"{stage}-http-error")
            try:
                raw = response.read(16385)
                if len(raw) > 16384:
                    return outcome(f"{stage}-invalid-response")
                payload = json.loads(raw)
            except (ValueError, RecursionError):
                return outcome(f"{stage}-invalid-response")
            if not isinstance(payload, dict):
                return outcome(f"{stage}-invalid-response")
            if stage == "health" and payload.get("status") != "ok":
                return outcome("health-not-ready")
            if stage == "health" and "startup_cache" in spec:
                from .model_startup_cache import CACHE_STATES

                value = payload.get("startup_cache")
                if type(value) is str and value in CACHE_STATES:
                    startup_cache = value
            if stage == "models":
                models = payload.get("data")
                if not isinstance(models, list):
                    return outcome("models-invalid-response")
                if not any(isinstance(item, dict) and item.get("id") == spec["alias"] for item in models):
                    return outcome("model-alias-mismatch")
        except ConnectionRefusedError:
            return outcome(f"{stage}-connection-refused")
        except TimeoutError:
            return outcome(f"{stage}-timeout")
        except (OSError, http.client.HTTPException):
            return outcome(f"{stage}-transport-error")
        finally:
            connection.close()
    return outcome("ready")


def model_slot_idle(config, *, environment=None):
    """Observe the owned native slot before probing the same process again."""
    spec = read_model_runtime(config)
    if spec is None:
        return False
    try:
        key = _key(spec, environment)
    except ValueError:
        return False
    connection = http.client.HTTPConnection("127.0.0.1", spec["port"], timeout=0.5)
    try:
        connection.request("GET", "/slots", headers={"Authorization": "Bearer " + key})
        response = connection.getresponse()
        if response.status != 200:
            return False
        raw = response.read(16385)
        if len(raw) > 16384:
            return False
        slots = json.loads(raw)
        return (
            isinstance(slots, list)
            and len(slots) == 1
            and isinstance(slots[0], dict)
            and slots[0].get("is_processing") is False
        )
    except (OSError, http.client.HTTPException, ValueError, RecursionError):
        return False
    finally:
        connection.close()


def _verify_file(path, digest, stop):
    actual = hashlib.sha256()
    with open(path, "rb") as stream:
        while chunk := stream.read(1024 * 1024):
            if stop.is_set():
                return False
            actual.update(chunk)
    if actual.hexdigest() != digest:
        raise ValueError("local-model-artifact-hash-mismatch")
    return not stop.is_set()


class WindowsLifetime:
    """Current wrapper joins its own nested job before any native child starts.

    The non-inherited handle kills descendants if this wrapper disappears. On
    normal shutdown, the caller first reaps its child, then disarms the job.
    """

    def __init__(self):
        class Basic(ctypes.Structure):
            _fields_ = [
                ("process_time", ctypes.c_longlong),
                ("job_time", ctypes.c_longlong),
                ("flags", wintypes.DWORD),
                ("minimum", ctypes.c_size_t),
                ("maximum", ctypes.c_size_t),
                ("active", wintypes.DWORD),
                ("affinity", ctypes.c_size_t),
                ("priority", wintypes.DWORD),
                ("scheduling", wintypes.DWORD),
            ]

        class Extended(ctypes.Structure):
            _fields_ = [
                ("basic", Basic),
                ("io", ctypes.c_ulonglong * 6),
                ("process_memory", ctypes.c_size_t),
                ("job_memory", ctypes.c_size_t),
                ("peak_process", ctypes.c_size_t),
                ("peak_job", ctypes.c_size_t),
            ]

        self.limits = Extended()
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        for name, args, result in (
            ("CreateJobObjectW", [ctypes.c_void_p, wintypes.LPCWSTR], wintypes.HANDLE),
            (
                "SetInformationJobObject",
                [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD],
                wintypes.BOOL,
            ),
            ("AssignProcessToJobObject", [wintypes.HANDLE, wintypes.HANDLE], wintypes.BOOL),
            ("GetCurrentProcess", [], wintypes.HANDLE),
            ("CloseHandle", [wintypes.HANDLE], wintypes.BOOL),
        ):
            function = getattr(self.kernel, name)
            function.argtypes, function.restype = args, result
        self.handle = self.kernel.CreateJobObjectW(None, None)
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            self._limits(0x2000)
            if not self.kernel.AssignProcessToJobObject(self.handle, self.kernel.GetCurrentProcess()):
                raise ctypes.WinError(ctypes.get_last_error())
        except BaseException:
            self.kernel.CloseHandle(self.handle)
            raise

    def _limits(self, flags):
        self.limits.basic.flags = flags
        if not self.kernel.SetInformationJobObject(
            self.handle, 9, ctypes.byref(self.limits), ctypes.sizeof(self.limits)
        ):
            raise ctypes.WinError(ctypes.get_last_error())

    def close(self):
        # Call only after the native child has been reaped. If disarming fails,
        # fail closed: retaining the armed handle until process exit kills all.
        self._limits(0)
        self.kernel.CloseHandle(self.handle)


def native_arguments(spec, port, *, restore_directory=None):
    vulkan = spec.get("vulkan")
    arguments = [
        spec["executable"],
        "--model",
        spec["model_file"],
        "--alias",
        spec["alias"],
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
        str(spec["context_size"]),
        "--threads",
        str(spec["threads"]),
        "--n-gpu-layers",
        str(vulkan["layers"]) if vulkan else "0",
        "--parallel",
        "1",
        "--cache-ram",
        "0",
    ]
    if vulkan:
        arguments += ["--device", vulkan["device"]]
    if "batch_size" in spec:
        arguments += ["--batch-size", str(spec["batch_size"])]
    if restore_directory is not None:
        arguments += ["--slot-save-path", str(restore_directory)]
    return arguments


def _launch_native(spec, port, environment, *, restore_directory=None):
    return subprocess.Popen(
        native_arguments(spec, port, restore_directory=restore_directory),
        cwd=str(Path(spec["executable"]).parent),
        env=environment,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )


def _stop_native(process):
    if process is not None and process.poll() is None:
        # Local inference has no console control channel in a Windows job.
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)


def _watch_native(process, stop):
    while not stop.wait(0.2):
        if process.poll() is not None:
            return process.returncode or 2
    return 0


def _private_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def _run_with_startup_cache(config, spec, environment, stop):
    import secrets

    from .model_gateway import ModelGateway
    from .model_startup_cache import restore_seed, stage_seed

    app_key = environment["LLAMA_API_KEY"]
    native_key = secrets.token_urlsafe(36)
    native_environment = environment | {"LLAMA_API_KEY": native_key}
    process = None
    try:
        with ModelGateway(spec["port"], app_key, native_key, spec["alias"]) as gateway:
            port = _private_port()
            # The native restore path is removed before any inference client is served.
            try:
                with tempfile.TemporaryDirectory(prefix="vance-model-startup-") as temporary:
                    staging = Path(temporary)
                    state, size = stage_seed(config, spec, staging, stop)
                    if stop.is_set():
                        return 0
                    if state == "staged":
                        process = _launch_native(spec, port, native_environment, restore_directory=staging)
                        restored = restore_seed(
                            port, native_key, process, stop, size=size, context_size=spec["context_size"]
                        )
                        state = "restored" if restored else "restore-failed"
            except OSError:
                state = "rejected"
            if state != "restored" and process is not None:
                _stop_native(process)
                process = None
                port = _private_port()
            if stop.is_set():
                return 0
            if process is None:
                process = _launch_native(spec, port, native_environment)
            gateway.native_port = port
            gateway.cache_state = state
            service = threading.Thread(
                target=gateway.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True
            )
            service.start()
            try:
                return _watch_native(process, stop)
            finally:
                gateway.shutdown()
                service.join()
    finally:
        _stop_native(process)


def run_model(config, stop):
    spec = read_model_runtime(config)
    if spec is None:
        raise ValueError("local-model-not-configured")
    if os.name != "nt":
        raise ValueError("local-model-supervision-requires-windows")
    environment = _environment(spec)
    artifacts = [
        (spec["executable"], spec["executable_sha256"]),
        (spec["model_file"], spec["model_sha256"]),
    ]
    if "vulkan" in spec:
        backend = Path(spec["executable"]).with_name("ggml-vulkan.dll")
        artifacts.append((backend, spec["vulkan"]["backend_sha256"]))
    for path, digest in artifacts:
        if not _verify_file(path, digest, stop):
            return 0
    lifetime = WindowsLifetime()
    process = None
    try:
        if "startup_cache" in spec:
            return _run_with_startup_cache(config, spec, environment, stop)
        process = _launch_native(spec, spec["port"], environment)
        return _watch_native(process, stop)
    finally:
        _stop_native(process)
        lifetime.close()
