"""Stage only a pinned, compatible public startup slot and restore it once."""

import hashlib
import http.client
import json
from pathlib import Path
import time


SLOT_FILE = "startup.bin"
SEED_FILE = "model-startup-cache.bin"
MAX_SLOT_BYTES = 1024**3
CACHE_STATES = {"restored", "absent", "incompatible", "rejected", "restore-failed"}


def cache_binding(config, spec):
    from .model_readiness import STARTUP_PROMPT, startup_capabilities
    from .model_runtime import DEFAULT_BATCH_SIZE
    from .reasoning import INSTRUCTION_VERSION, SYSTEM, _plan_schema
    from .profiles import profile_instruction

    reasoning = config["reasoning"]
    catalog = startup_capabilities(config)
    public_recipe = {
        "format": 1,
        "model": {name: spec[name] for name in ("executable_sha256", "model_sha256", "context_size")},
        "instructions": [INSTRUCTION_VERSION, SYSTEM, STARTUP_PROMPT],
        "template": [reasoning.get("system_message_mode", "separate"), reasoning.get("local_thinking")],
        "profile": profile_instruction({"communication": {"version": 1, "wording_profile": "friend"}}, "sms"),
        "catalog": catalog,
        "schema": _plan_schema(catalog),
    }
    batch_size = spec.get("batch_size", DEFAULT_BATCH_SIZE)
    if batch_size != DEFAULT_BATCH_SIZE:
        public_recipe["logical_batch_size"] = batch_size
    if "vulkan" in spec:
        public_recipe["vulkan"] = spec["vulkan"]
    data = json.dumps(public_recipe, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode(
        "utf-8"
    )
    return hashlib.sha256(data).hexdigest()


def stage_seed(config, spec, temporary_directory, stop):
    """Read one bounded local file. No native process sees a rejected seed."""
    metadata = spec["startup_cache"]
    if metadata["binding"] != cache_binding(config, spec):
        return "incompatible", 0
    source = Path(config["state_directory"]) / SEED_FILE
    try:
        size = source.stat().st_size
    except FileNotFoundError:
        return "absent", 0
    except OSError:
        return "rejected", 0
    try:
        if not source.is_file() or source.is_symlink() or not 0 < size <= MAX_SLOT_BYTES:
            return "rejected", 0
        expected = size
        digest = hashlib.sha256()
        with source.open("rb") as incoming, (temporary_directory / SLOT_FILE).open("xb") as staged:
            while expected:
                if stop.is_set():
                    return "rejected", 0
                chunk = incoming.read(min(1024 * 1024, expected))
                if not chunk:
                    return "rejected", 0
                staged.write(chunk)
                digest.update(chunk)
                expected -= len(chunk)
            if incoming.read(1) or digest.hexdigest() != metadata["sha256"]:
                return "rejected", 0
    except OSError:
        return "rejected", 0
    return "staged", size


def restore_seed(port, key, launch, stop, *, size, context_size):
    """Wait for the owned native transport, then issue one restore with its private key."""
    deadline = time.monotonic() + 45
    authorization = {"Authorization": "Bearer " + key}
    while not stop.is_set() and launch.poll() is None and time.monotonic() < deadline:
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=0.4)
        try:
            connection.request("GET", "/health", headers=authorization)
            with connection.getresponse() as response:
                if response.status == 200 and json.loads(response.read(4096)).get("status") == "ok":
                    break
        except (OSError, http.client.HTTPException, ValueError, AttributeError, RecursionError):
            pass
        finally:
            connection.close()
        stop.wait(0.2)
    else:
        return False
    if stop.is_set() or launch.poll() is not None:
        return False
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=8)
    try:
        connection.request(
            "POST",
            "/slots/0?action=restore",
            json.dumps({"filename": SLOT_FILE}),
            headers=authorization | {"Content-Type": "application/json"},
        )
        with connection.getresponse() as response:
            if response.status != 200:
                return False
            raw = response.read(4097)
        value = json.loads(raw) if len(raw) <= 4096 else None
        return (
            isinstance(value, dict)
            and type(value.get("id_slot")) is int
            and value["id_slot"] == 0
            and value.get("filename") == SLOT_FILE
            and type(value.get("n_restored")) is int
            and 0 < value["n_restored"] <= context_size
            and type(value.get("n_read")) is int
            and value["n_read"] == size
        )
    except (OSError, http.client.HTTPException, ValueError, RecursionError):
        return False
    finally:
        connection.close()
