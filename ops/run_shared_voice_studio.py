"""Launch one private, owned Studio session using the shared VANCE runtime.

Run with the project's existing voice-lab Python environment. No network
downloads, carrier adapters, dispatch workers, or public listeners are started.
The default is a separate durable local crew profile, not the owner account.
An explicit owner review mode may enable the existing saved Google grant.
"""

from __future__ import annotations

import argparse
import errno
from contextlib import ExitStack, contextmanager
import hashlib
import http.client
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import socket
import sqlite3
import subprocess
import sys
import threading
import time
from urllib.parse import urlsplit
from uuid import uuid4
import wave
from io import BytesIO
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / ".vance"
STUDIO = PRIVATE / "studio"
SOURCE = ROOT / "prototype"
sys.path.insert(0, str(SOURCE))

LLAMA = PRIVATE / "assets/llama-b12428-win-cpu-x64/llama-server.exe"
LLAMA_VULKAN = PRIVATE / "vulkan-probe-b12428/release/llama-server.exe"
VULKAN_BACKEND_HASH = "aeea1d78ed3b8cb11acbfb282840c7fd931ca62dacd2fe28c2c73febfdbf1e61"
QWEN = PRIVATE / "assets/models/Qwen_Qwen3-4B-Instruct-2507-Q4_K_M.gguf"
VOSK = PRIVATE / "assets/vosk-model-small-en-us-0.15"
WHISPER_FINAL = PRIVATE / "whisper-tiny-en-d026532"
SHERPA_REVIEW_DEPS = PRIVATE / "zipformer-lab/deps"
POCKET = PRIVATE / "pocket-tts-v4.0.1"
POCKET_EXE = POCKET / "pocket-tts-3.3.0-x86_64-pc-windows-msvc/pocket-tts.exe"
SNAPSHOTS = POCKET / "hf-cache/hub/models--kyutai--pocket-tts-without-voice-cloning/snapshots"
POCKET_WEIGHTS = SNAPSHOTS / "a7056f505a4a8ca72d8b5fb1440071d6f1a35739/languages/english/model.safetensors"
POCKET_TOKENIZER = SNAPSHOTS / "00eac05ed3d16bdc3f6b5d598874019c34a89214/languages/english/tokenizer.json"
POCKET_VOICE = (
    SNAPSHOTS / "a3055dcb533cf2ec90458008a01e7cef550bae2a/languages/english/embeddings/george.safetensors"
)
POCKET_CONFIG = POCKET / "offline-english.yaml"

# Baseline hashes of the already installed assets used by the earlier local
# model and speech tests. These are not new downloads or a provenance claim.
LLAMA_HASH = "e79c1c2d1a6ce09768cb5805f1b349f5676758cb652a5b24a8c047f16577210e"
QWEN_HASH = "2fde00ce69dd4899c70d020845e2638353015bba0fdf161b3eb965f2bca4464e"
POCKET_HASHES = {
    POCKET_EXE: "813cabfc2f8fc7a4e5310deda6025426b3164610dd9f3c3098a6078e5cc1895a",
    POCKET_WEIGHTS: "4c56cbd171c63e8a26ea61f5d48b8a0cd8f3c51f4652c0ab9a19bfcced8c931d",
    POCKET_TOKENIZER: "f498428e1eafee50492f7be13dc9bfafcfc12e508cd0eb1b01c92ecd5d8c6687",
    POCKET_VOICE: "fc5ff4439cbbb532b69d2762524b55844e03352102f13376f2fa00443bc04090",
}
KEY_ENV = "VANCE_LOCAL_MODEL_KEY"


class StudioError(RuntimeError):
    """A fixed diagnostic code, safe to display without sensitive state."""


class StudioStopped(Exception):
    pass


def parser():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--profile", default="crew-studio", help="Isolated persistent local crew profile")
    cli.add_argument("--timezone", default="America/Chicago")
    cli.add_argument("--ephemeral", action="store_true", help="Use a new isolated profile state per launch")
    cli.add_argument("--owner-config", type=Path, help="Explicit existing owner config (no workers/adapters)")
    cli.add_argument("--owner-account", help="Existing enabled and provisioned owner account ID")
    cli.add_argument(
        "--owner-local-review",
        action="store_true",
        help="Enable exact local review using the specified owner's independently protected provider grants",
    )
    cli.add_argument(
        "--reconnect-google",
        action="store_true",
        help="Explicitly renew the same saved Google identity via interactive consent before owner Studio startup",
    )
    cli.add_argument(
        "--owner-offline",
        action="store_true",
        help="Use existing owner context and exact local reminders without loading any provider credentials",
    )
    cli.add_argument(
        "--open-browser",
        action="store_true",
        help="Open private preparation in the local browser, then Studio when ready",
    )
    cli.add_argument("--minutes", type=int, default=30, choices=range(1, 31))
    cli.add_argument("--threads", type=int, default=6, choices=range(1, 17))
    cli.add_argument(
        "--asr-final-review",
        action="store_true",
        help="Opt into pinned offline Whisper alternate for manual private transcript review; Vosk remains primary",
    )
    cli.add_argument(
        "--device",
        choices=("cpu", "vulkan"),
        default="cpu",
        help="Use the pinned opt-in Intel Vulkan runtime; CPU remains the default and fallback",
    )
    cli.add_argument("--context-size", type=int, default=8192, choices=(2048, 4096, 8192))
    model_mode = cli.add_mutually_exclusive_group()
    model_mode.add_argument(
        "--warm-model",
        action="store_true",
        help="Explicitly lease the existing pinned local warm model with the same recipe; never start a second model",
    )
    model_mode.add_argument(
        "--prefer-warm-model",
        action="store_true",
        help="Opt in to reusing a verified matching idle warm host when present; otherwise cold only if no host is held",
    )
    cli.add_argument("--url-file", type=Path, help="New private URL file under .vance, removed on shutdown")
    cli.add_argument("--startup-url-file", type=Path, help="Headless proof only: new private preparation URL file")
    cli.add_argument("--stop-file", type=Path, help="New path under .vance; create this file to stop")
    cli.add_argument("--report-file", type=Path, help="New redacted readiness/cleanup JSON under .vance")
    speech_mode = cli.add_mutually_exclusive_group()
    speech_mode.add_argument(
        "--no-expressive-speech", action="store_true", help="Use the installed local voice instead"
    )
    speech_mode.add_argument(
        "--quantize-speech",
        action="store_true",
        help="Explicit local Pocket int8 listening trial; default expressive voice path remains unchanged",
    )
    return cli


def private_file(path: Path, *, base: Path = PRIVATE) -> Path:
    resolved = path.resolve()
    if not resolved.is_relative_to(base.resolve()) or resolved.exists():
        raise StudioError("output-must-be-new-private-file")
    resolved.parent.mkdir(parents=True, exist_ok=True)
    return resolved


def isolated_environment(key=None, *, inherited=None):
    """Native/Python children must not inherit provider secrets or proxy routing."""
    allowed = {
        "SYSTEMROOT",
        "WINDIR",
        "SYSTEMDRIVE",
        "TEMP",
        "TMP",
        "PATH",
        "LOCALAPPDATA",
        "APPDATA",
        "USERPROFILE",
        "HOMEDRIVE",
        "HOMEPATH",
        "PROGRAMFILES",
        "PROGRAMFILES(X86)",
        "COMSPEC",
        "PATHEXT",
    }
    inherited = os.environ if inherited is None else inherited
    environment = {name: value for name, value in inherited.items() if name.upper() in allowed}
    environment.update(
        PYTHONPATH=str(SOURCE),
        PYTHONNOUSERSITE="1",
        PYTHONDONTWRITEBYTECODE="1",
        HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1",
        HF_HOME=str(POCKET / "hf-cache"),
        NO_PROXY="127.0.0.1,localhost,::1",
    )
    if key is not None:
        environment[KEY_ENV] = key
    return environment


def python_executable(environment):
    # The venv redirector otherwise creates a second process not represented
    # by our owned handle on Windows. This mirrors the existing supervisor.
    base_executable = getattr(sys, "_base_executable", sys.executable)
    if sys.platform == "win32" and sys.executable != base_executable:
        environment = environment | {"__PYVENV_LAUNCHER__": sys.executable}
        return base_executable, environment
    return sys.executable, environment


def ports(count=3):
    """Reserve distinct loopback port numbers while enumerating them."""
    with ExitStack() as held:
        values = []
        for _ in range(count):
            listener = held.enter_context(socket.socket(socket.AF_INET, socket.SOCK_STREAM))
            listener.bind(("127.0.0.1", 0))
            values.append(listener.getsockname()[1])
    return values


def _windows_listener_present(port):
    """Read Windows LISTEN tables, return a selected-port boolean only.

    A short loopback connect on this Windows build yields WSAEWOULDBLOCK
    for about two seconds even when nothing is listening. The OS table is
    immediate and independent of TCP's refusal timer. Inspect neither the
    names nor the identities of unrelated processes; any same-port listener
    on IPv4 or IPv6 is conservatively present, not attributable to Studio.
    """
    import ctypes

    dword = ctypes.c_uint32

    class Row4(ctypes.Structure):
        _fields_ = [
            (name, dword)
            for name in ("state", "local_addr", "local_port", "remote_addr", "remote_port", "pid")
        ]

    class Row6(ctypes.Structure):
        _fields_ = [
            ("local_addr", ctypes.c_ubyte * 16),
            ("local_scope", dword),
            ("local_port", dword),
            ("remote_addr", ctypes.c_ubyte * 16),
            ("remote_scope", dword),
            ("remote_port", dword),
            ("state", dword),
            ("pid", dword),
        ]

    try:
        # LOAD_LIBRARY_SEARCH_SYSTEM32 avoids the working-directory DLL path.
        api = ctypes.WinDLL("iphlpapi.dll", winmode=0x800).GetExtendedTcpTable
        api.argtypes = (ctypes.c_void_p, ctypes.POINTER(dword), ctypes.c_int32, dword, ctypes.c_int32, dword)
        api.restype = dword
        for family, row_type in ((socket.AF_INET, Row4), (socket.AF_INET6, Row6)):

            class Header(ctypes.Structure):
                _fields_ = [("count", dword), ("first", row_type)]

            size = dword(0)
            # TCP_TABLE_OWNER_PID_LISTENER = 3; reserved argument must be zero.
            if api(None, ctypes.byref(size), False, family, 3, 0) not in (0, 122):
                return None
            buffer = None
            for _ in range(3):
                if not 4 <= size.value <= 8 * 1024 * 1024:
                    return None
                buffer = ctypes.create_string_buffer(size.value)
                result = api(buffer, ctypes.byref(size), False, family, 3, 0)
                if result == 0:
                    break
                if result != 122:
                    return None
                buffer = None
            if buffer is None or result != 0:
                return None
            count = dword.from_buffer_copy(buffer).value
            offset, stride = Header.first.offset, ctypes.sizeof(row_type)
            if offset > len(buffer) or count > (len(buffer) - offset) // stride:
                return None
            for index in range(count):
                row = row_type.from_buffer_copy(buffer, offset + index * stride)
                if row.state == 2 and socket.ntohs(row.local_port & 0xFFFF) == port:
                    return True
        return False
    except (AttributeError, OSError, ValueError, OverflowError):
        return None


def loopback_port_state(port, *, timeout=0.2):
    """OS listener absence or explicit refusal proves a selected port closed.

    A timeout or other socket error is not closure. No arbitrary network
    addresses, external provider requests or process termination.
    """
    if type(port) is not int or not 1 <= port <= 65535 or timeout <= 0:
        return "indeterminate"
    if sys.platform == "win32":
        present = _windows_listener_present(port)
        if present is not None:
            return "open" if present else "absent"
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(timeout)
            result = sock.connect_ex(("127.0.0.1", port))
    except OSError:
        return "indeterminate"
    if result == 0:
        return "open"
    if result in (errno.ECONNREFUSED, getattr(errno, "WSAECONNREFUSED", 10061)):
        return "refused"
    return "indeterminate"


def socket_closed(port):
    return loopback_port_state(port) in {"absent", "refused"}


def confirm_port_cleanup(
    roles, *, budget=4.0, interval=0.1, probe=None, clock=time.monotonic, sleep=time.sleep
):
    """Bounded per-role shutdown proof after every owned process handle exited.

    Two consecutive listener-absence/refusal observations per started role, in a complete pass,
    distinguish a brief shutdown lag from a persistent or reappearing listener.
    The latter may be a reused port; this probe cannot attribute ownership and
    never kills anything. Unstarted reservations are explicitly excluded.
    """
    probe = loopback_port_state if probe is None else probe
    started = clock()
    deadline = started + budget
    detail = {
        name: {
            "port": port,
            "attempts": 0,
            "first_state": None,
            "last_state": None,
            "consecutive_closed": 0,
            "observed_open": False,
            "observed_indeterminate": False,
            "observed_closed": False,
            "reopened_after_closed": False,
            "status": "not-started" if port is None else "unverified",
        }
        for name, port in roles.items()
    }
    active = {name: port for name, port in roles.items() if port is not None}
    complete = not active
    while active:
        checked = 0
        for name, port in active.items():
            remaining = deadline - clock()
            if remaining <= 0:
                break
            row = detail[name]
            state = probe(port, timeout=min(0.2, remaining))
            if state not in {"absent", "refused", "open", "indeterminate"}:
                state = "indeterminate"
            if row["attempts"] == 0:
                row["first_state"] = state
            row["attempts"] += 1
            row["last_state"] = state
            if state in {"absent", "refused"}:
                row["observed_closed"] = True
                row["consecutive_closed"] += 1
            else:
                row["consecutive_closed"] = 0
                if state == "open":
                    row["observed_open"] = True
                    if row["observed_closed"]:
                        row["reopened_after_closed"] = True
                else:
                    row["observed_indeterminate"] = True
            checked += 1
        if checked == len(active) and all(detail[name]["consecutive_closed"] >= 2 for name in active):
            complete = True
            break
        remaining = deadline - clock()
        if remaining <= 0:
            break
        sleep(min(interval, remaining))
    for name in active:
        row = detail[name]
        if row["consecutive_closed"] >= 2:
            row["status"] = (
                "closed-immediately"
                if not row["observed_open"] and not row["observed_indeterminate"]
                else "closed-after-wait"
            )
        elif row["last_state"] == "open":
            row["status"] = "listener-present-unattributed"
        else:
            row["status"] = "closure-unverified"
    return {"closed": complete, "wait_ms": round((clock() - started) * 1000), "roles": detail}


def wait_until(check, children, stop, seconds, error_code):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if stop.is_set():
            raise StudioStopped
        if any(child.poll() is not None for child in children):
            raise StudioError(error_code)
        result = check()
        if result:
            return result
        stop.wait(0.2)
    raise StudioError(error_code)


def model_configuration(state, port, threads, context_size, device="cpu"):
    if device not in ("cpu", "vulkan"):
        raise StudioError("unsupported-local-studio-device")
    result: dict[str, Any] = {
        "version": 1,
        "state_directory": str(state),
        "reasoning": {
            "endpoint": f"http://127.0.0.1:{port}/v1/chat/completions",
            "model": "vance-local",
            "api_key_env": KEY_ENV,
            "daily_call_limit": 100,
            "timeout_seconds": 60,
            "max_tokens": 384,
            "local_runtime": {
                "executable": str(LLAMA if device == "cpu" else LLAMA_VULKAN),
                "executable_sha256": LLAMA_HASH,
                "model_file": str(QWEN),
                "model_sha256": QWEN_HASH,
                "threads": threads,
                "context_size": context_size,
            },
        },
    }
    if device == "vulkan":
        result["reasoning"]["local_runtime"]["vulkan"] = {
            "device": "Vulkan0",
            "layers": 99,
            "backend_sha256": VULKAN_BACKEND_HASH,
        }
    return result


def check_model_mode(args):
    from imperium.pilot.studio_warm_model import warm_host_active

    # Called under the same Studio lock that warm-host startup briefly claims.
    # Do not silently fall back to an extra native process or adopt an old one.
    if args.prefer_warm_model:
        if args.warm_model:
            raise StudioError("warm-model-mode-conflict")
        from imperium.pilot.studio_model_preference import observe_preferred_model
        from imperium.pilot.studio_warm_model import WarmModelError, recipe_fingerprint

        try:
            recipe = model_configuration(STUDIO, 1, args.threads, args.context_size, args.device)
            selected = observe_preferred_model(
                STUDIO / "warm-model", recipe_fingerprint(recipe), args.minutes
            )
        except WarmModelError as error:
            raise StudioError(str(error)) from None
        # One selection under the launch guard. Subsequent lease acquisition
        # and authenticated idle preflight can still fail; never retry as cold.
        args.warm_model = selected == "warm"
        return
    active = warm_host_active(STUDIO / "warm-model")
    if args.warm_model and not active:
        raise StudioError("warm-model-not-running")
    if active and not args.warm_model:
        raise StudioError("warm-model-running-select-warm-or-stop")


def acquire_model_lease(args, state, stop):
    from imperium.pilot.studio_warm_model import WarmLease, WarmModelError, recipe_fingerprint

    recipe = model_configuration(state, 1, args.threads, args.context_size, args.device)
    try:
        return WarmLease(STUDIO / "warm-model", recipe_fingerprint(recipe), args.minutes, stop=stop)
    except WarmModelError as exc:
        if stop.is_set():
            raise StudioStopped from None
        raise StudioError(str(exc)) from None


def voice_child_options(args, owner, speech_port):
    """Only explicit owner-offline intent can select the child's offline mode."""
    options = []
    if not owner:
        options += ["--crew-timezone", args.timezone]
    if args.owner_local_review:
        options += ["--owner-local-review"]
    if args.owner_offline:
        options += ["--owner-offline"]
    if args.asr_final_review:
        options += ["--final-review-model", str(WHISPER_FINAL)]
    if speech_port is not None:
        options += [
            "--local-speech-port",
            str(speech_port),
            "--stock-voice-root",
            str(PRIVATE),
            "--stock-george",
            str(POCKET_VOICE),
        ]
    return options


def read_owner_state(path, account):
    """Do not create, enable, migrate, or load secrets from an owner database."""
    from imperium.pilot.config import read_config

    try:
        config = read_config(path)
        state = Path(config["state_directory"]).resolve()
        database = state / "pilot.sqlite3"
        if not database.is_file():
            raise StudioError("owner-state-not-found")
        connection = sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            row = connection.execute(
                "SELECT sms_provider,enabled,provisioned FROM accounts WHERE id=?", (account,)
            ).fetchone()
        finally:
            connection.close()
        if row is None or row[0] == "local" or row[1:] != (1, 1):
            raise StudioError("owner-route-not-enabled-and-verified")
        return state
    except (OSError, ValueError, KeyError, sqlite3.Error) as exc:
        raise StudioError("owner-state-unavailable") from exc


def profile_state(args, run_directory, guards):
    from imperium.pilot.supervision import RuntimeLock

    if bool(args.owner_config) != bool(args.owner_account):
        raise StudioError("owner-config-and-account-required-together")
    if args.owner_local_review and not args.owner_config:
        raise StudioError("owner-review-requires-explicit-owner-config-and-account")
    if args.reconnect_google and not args.owner_local_review:
        raise StudioError("google-reconnect-requires-explicit-owner-review")
    if args.owner_offline and (not args.owner_local_review or args.reconnect_google):
        raise StudioError("owner-offline-requires-explicit-owner-and-no-provider-reconnect")
    if args.owner_config:
        if args.ephemeral:
            raise StudioError("owner-mode-cannot-use-ephemeral-state")
        state = read_owner_state(args.owner_config, args.owner_account)
        # Never overlap an existing (or newly started) real dispatch worker.
        guard = RuntimeLock(state / "runtime/worker.lock")
        if not guard.claim():
            raise StudioError("owner-dispatch-worker-is-active")
        guards.callback(guard.close)
        # Recheck after claiming the guard, then leave the account unchanged.
        state = read_owner_state(args.owner_config, args.owner_account)
        return state, args.owner_account, True
    if not re.fullmatch(r"crew-[a-z][a-z0-9_-]{0,31}", args.profile):
        raise StudioError("invalid-local-crew-profile")
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    try:
        ZoneInfo(args.timezone)
    except (ValueError, ZoneInfoNotFoundError) as exc:
        raise StudioError("invalid-profile-timezone") from exc
    state = (run_directory / "ephemeral-profile") if args.ephemeral else STUDIO / "profiles" / args.profile
    if not state.resolve().is_relative_to(STUDIO.resolve()):
        raise StudioError("invalid-local-profile-location")
    state.mkdir(parents=True, exist_ok=True)
    return state, args.profile, False


def owner_review_settings(args, state, *, inherited=None):
    """Expose only explicitly configured independent provider keys to the voice child."""
    if not args.owner_local_review:
        return {}, {}
    from imperium.pilot.config import (
        configured_read_capabilities,
        read_config,
    )
    from imperium.pilot.read_providers import READ_PROVIDERS, CANVAS

    if not args.owner_config or not args.owner_account:
        raise StudioError("owner-review-requires-explicit-owner-config-and-account")
    inherited = os.environ if inherited is None else inherited
    try:
        config = read_config(args.owner_config)
        if Path(config["state_directory"]).resolve() != state.resolve():
            raise StudioError("owner-review-state-mismatch")
        if args.owner_offline:
            if args.reconnect_google:
                raise StudioError("owner-offline-requires-no-provider-reconnect")
            return {}, {}
        selected: dict[str, Any] = {}
        keys: dict[str, str] = {}
        todo_create_profile = None
        if "microsoft_todo_create" in config:
            from imperium.pilot.microsoft_todo_create_setup import validate_runtime_profile
            from imperium.pilot.contracts import ProviderError

            try:
                todo_create_profile = validate_runtime_profile(config)
            except ProviderError:
                raise StudioError("owner-review-microsoft-todo-create-configuration-unavailable") from None
        read_specs = {spec.config_key: spec for spec in READ_PROVIDERS}
        profiles = (
            ("google", bool(config.get("google"))),
            *(
                (
                    spec.config_key,
                    bool(
                        configured_read_capabilities(
                            {spec.config_key: config.get(spec.config_key, {})} if spec == CANVAS else config,
                            spec,
                        )
                    ),
                )
                for spec in READ_PROVIDERS
            ),
        )
        for provider, enabled in profiles:
            if not enabled:
                continue
            key_env = config[provider]["encryption_key_env"]
            # Constrain each independent provider to its own protected key
            # namespace; a config cannot select an unrelated environment variable.
            label = "workspace" if provider == "google_workspace" else provider
            namespace = (
                r"VANCE_WORKSPACE_(?:[A-Z0-9_]*ENCRYPTION_KEY|KEY)"
                if provider == "google_workspace"
                else rf"VANCE_{provider.upper()}_[A-Z0-9_]*ENCRYPTION_KEY"
            )
            if (
                not isinstance(key_env, str)
                or not re.fullmatch(namespace, key_env)
                or key_env.startswith("VANCE_MICROSOFT_TODO_CREATE_")
            ):
                raise StudioError(f"owner-review-invalid-{label}-key-reference")
            key = inherited.get(key_env)
            if not key:
                raise StudioError(f"owner-review-protected-{label}-key-unavailable")
            selected[provider] = {"encryption_key_env": key_env}
            if provider == "google":
                client = config[provider].get("client_secrets_file")
                if isinstance(client, str) and Path(client).is_absolute() and Path(client).is_file():
                    selected[provider]["client_secrets_file"] = client
            if provider != "google":
                selected[provider].update(enabled=True, operations=config[provider]["operations"])
                # The minimized child profile must retain fields which the
                # already-validated transient host requires, never credentials.
                if read_specs[provider].metadata_retention == "transient-only":
                    selected[provider]["metadata_retention"] = "transient-only"
                if provider == "microsoft_teams":
                    for field in ("client_id", "tenant_id", "expected_subject"):
                        selected[provider][field] = config[provider][field]
                elif provider in {"airtable", "todoist", "figma"}:
                    selected[provider]["expected_subject"] = config[provider]["expected_subject"]
                elif provider == "mastodon":
                    for field in ("expected_subject", "expected_list_id", "expected_app_id", "account_context"):
                        selected[provider][field] = config[provider][field]
                elif provider == "vimeo":
                    for field in ("expected_subject", "expected_video_id", "expected_app_id", "account_context"):
                        selected[provider][field] = config[provider][field]
                elif provider == "smartsheet":
                    for field in ("expected_subject", "expected_smartsheet_account_id", "client_id", "api_host", "expected_sheet_id", "expected_row_id", "expected_column_id", "account_context", "existing_business_enterprise_entitlement"):
                        selected[provider][field] = config[provider][field]
                elif provider == "zotero":
                    for field in ("expected_subject", "expected_item_key", "expected_item_type", "account_context"):
                        selected[provider][field] = config[provider][field]
                elif provider == "wrike":
                    for field in ("expected_subject", "expected_wrike_account_id", "client_id", "api_host", "expected_schedule_id", "account_context", "existing_work_schedule_entitlement"):
                        selected[provider][field] = config[provider][field]
                elif provider == "microsoft_lists":
                    for field in ("expected_subject", "tenant_id", "expected_site_id", "expected_list_id", "client_id", "account_context"):
                        selected[provider][field] = config[provider][field]
                elif provider == "sentry":
                    for field in ("expected_subject", "expected_organization_id", "client_id", "region", "account_context"):
                        selected[provider][field] = config[provider][field]
                elif provider == "microsoft_shifts":
                    for field in ("expected_subject", "tenant_id", "expected_team_id", "client_id", "account_context", "entitlement"):
                        selected[provider][field] = config[provider][field]
                elif provider == "microsoft_planner":
                    for field in ("expected_subject", "tenant_id", "expected_group_id", "client_id", "account_context"):
                        selected[provider][field] = config[provider][field]
                elif provider == "youtube":
                    for field in ("expected_subject", "expected_channel_id", "account_context"):
                        selected[provider][field] = config[provider][field]
                elif provider == "google_search_console":
                    for field in ("expected_subject", "account_context"):
                        selected[provider][field] = config[provider][field]
                elif provider == "google_analytics":
                    for field in ("expected_subject", "expected_analytics_account_id", "account_context"):
                        selected[provider][field] = config[provider][field]
                elif provider == "confluence":
                    for field in ("expected_subject", "expected_cloud_id", "expected_site_url", "account_context"):
                        selected[provider][field] = config[provider][field]
                elif provider == "box":
                    for field in ("expected_subject", "expected_enterprise_id", "account_context"):
                        selected[provider][field] = config[provider][field]
                elif provider == "monday":
                    for field in ("expected_subject", "expected_monday_account_id", "account_context"):
                        selected[provider][field] = config[provider][field]
                elif provider == "miro":
                    for field in ("expected_subject", "expected_team_id", "account_context"):
                        selected[provider][field] = config[provider][field]
                elif provider == "calendly":
                    for field in ("expected_subject", "expected_organization_id", "client_id", "account_context"):
                        selected[provider][field] = config[provider][field]
                elif provider == "jira":
                    for field in ("expected_subject", "expected_cloud_id", "expected_site_url", "account_context"):
                        selected[provider][field] = config[provider][field]
                elif provider == "hubspot":
                    for field in ("expected_subject", "expected_portal_id", "expected_app_id", "client_id", "account_context"):
                        selected[provider][field] = config[provider][field]
                elif provider == "zoom":
                    for field in ("expected_subject", "expected_account_id", "account_context"):
                        selected[provider][field] = config[provider][field]
                elif provider == "google_chat":
                    for field in ("client_id", "account_context"):
                        selected[provider][field] = config[provider][field]
                if todo_create_profile is not None and provider in {
                    "microsoft_todo",
                    "outlook_mail",
                    "outlook_calendar",
                    "outlook_contacts",
                    "onedrive",
                    "microsoft_onenote",
                    "microsoft_teams",
                }:
                    selected[provider]["client_id"] = config[provider]["client_id"]
            keys[key_env] = key
        if "google_tasks_create" in config:
            from imperium.pilot.google_tasks_create_setup import validate_profile, _key_material

            validate_profile(config, args.owner_config, checkout_root=Path(__file__).resolve().parents[1])
            key_env = config["google_tasks_create"]["encryption_key_env"]
            key = inherited.get(key_env)
            material = _key_material(key)
            if (
                material is None
                or key_env in keys
                or key in keys.values()
                or any(_key_material(other) == material for other in keys.values())
            ):
                raise StudioError("owner-review-protected-google-tasks-create-key-unavailable")
            selected["google_tasks_create"] = {
                **config["google_tasks_create"],
                "client_secrets_file": str(
                    Path(config["google_tasks_create"]["client_secrets_file"]).resolve()
                ),
            }
            keys[key_env] = key
        if todo_create_profile is not None:
            from imperium.pilot.google_tasks_create_setup import _key_material

            key_env = todo_create_profile.key_ref
            key = inherited.get(key_env)
            material = _key_material(key)
            if (
                not isinstance(key, str)
                or not re.fullmatch(r"[A-Za-z0-9_-]{43}=", key)
                or material is None
                or key_env in keys
                or key in keys.values()
                or any(_key_material(other) == material for other in keys.values())
            ):
                raise StudioError("owner-review-protected-microsoft-todo-create-key-unavailable")
            selected["microsoft_todo_create"] = {
                "enabled": True,
                "operations": list(todo_create_profile.operations),
                "client_id": todo_create_profile.client_id,
                "tenant_id": todo_create_profile.tenant_id,
                "expected_subject": todo_create_profile.expected_subject,
                "encryption_key_env": key_env,
            }
            keys[key_env] = key
        for provider in ("todoist", "figma", "zoom", "hubspot", "jira", "calendly", "miro", "monday", "box", "confluence", "google_analytics", "google_search_console", "youtube", "microsoft_planner", "sentry", "microsoft_lists", "wrike", "zotero", "smartsheet", "vimeo", "mastodon", "microsoft_shifts"):
            if provider not in selected:
                continue
            from imperium.pilot.google_tasks_create_setup import _key_material

            ref = selected[provider]["encryption_key_env"]
            material = _key_material(keys.get(ref))
            if material is None or any(
                peer.casefold() != ref.casefold() and _key_material(value) == material
                for peer, value in keys.items()
            ):
                raise StudioError(f"owner-review-protected-{provider}-key-not-independent")
        if not selected:
            raise StudioError("owner-review-provider-configuration-unavailable")
        return selected, keys
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise StudioError("owner-review-google-configuration-unavailable") from exc


def voice_child_environment(args, base, review_environment):
    """Only the voice child may load the optional local ASR or protected grants."""
    selected = base | review_environment
    # Explicit public operator identifier only; never propagate it to the
    # model/speech children or Offline/private profile. The relay validates it.
    if getattr(args, "owner_local_review", False) and not getattr(args, "owner_offline", False):
        # Existing public, pinned SDK wheels only; relay admission revalidates
        # the lock and exact bytes. No new download or ambient SDK import.
        learn_sdk = Path(
            os.environ.get("VANCE_LEARN_PUBLIC_SDK_ROOT")
            or ROOT / ".vance/microsoft-learn-mcp-20261201-pinned-query"
        )
        if (learn_sdk / "wheel-lock.json").is_file():
            selected["VANCE_LEARN_PUBLIC_SDK_ROOT"] = str(learn_sdk.resolve())
        public_agent = os.environ.get("VANCE_WIKIPEDIA_PUBLIC_USER_AGENT")
        if public_agent:
            selected["VANCE_WIKIPEDIA_PUBLIC_USER_AGENT"] = public_agent
    if args.asr_final_review:
        if not WHISPER_FINAL.is_dir() or not SHERPA_REVIEW_DEPS.is_dir():
            raise StudioError("local-final-review-assets-unavailable")
        selected["PYTHONPATH"] = os.pathsep.join((str(SOURCE), str(SHERPA_REVIEW_DEPS)))
    return selected


def prepare_owner_reconnect(args, state, account, review_config, report):
    if not args.reconnect_google:
        return
    if not args.owner_local_review or not args.owner_config or "google" not in review_config:
        raise StudioError("google-reconnect-requires-explicit-owner-review")
    from imperium.pilot.config import read_config
    from imperium.pilot.contracts import ProviderError
    from imperium.pilot.store import Store
    from imperium.pilot.studio_google_setup import reconnect_existing

    config = read_config(args.owner_config)
    began = time.monotonic()
    print(
        "Google reconnection requires consent in your browser. Select the same existing Google account.",
        flush=True,
    )
    try:
        result = reconnect_existing(config, Store(state / "pilot.sqlite3"), account)
    except (ProviderError, OSError, ValueError) as exc:
        raise StudioError("google-reconnect-not-completed") from exc
    if result != {"connected": True, "same_identity": True, "provider_read_verified": False}:
        raise StudioError("google-reconnect-unverified")
    report.update(
        google_reconnected=True,
        google_provider_read_verified=False,
        google_consent_ms=round((time.monotonic() - began) * 1000),
    )


def validate_pocket(stop):
    """Use only the exact cached local model, tokenizer and voice paths."""
    for path, expected_hash in POCKET_HASHES.items():
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                if stop.is_set():
                    raise StudioStopped
                digest.update(chunk)
        if digest.hexdigest() != expected_hash:
            raise StudioError("local-speech-asset-hash-mismatch")
    content = POCKET_CONFIG.read_text(encoding="utf-8-sig")
    active = "\n".join(line.split("#", 1)[0] for line in content.splitlines())
    expected = {
        "weights_path": POCKET_WEIGHTS.resolve(),
        "weights_path_without_voice_cloning": POCKET_WEIGHTS.resolve(),
        "tokenizer_path": POCKET_TOKENIZER.resolve(),
    }
    paths = re.findall(
        r'^\s*([a-z_]*_path(?:_without_voice_cloning)?):\s*"([^"\r\n]+)"\s*$', active, flags=re.MULTILINE
    )
    if (
        len(paths) != len(expected)
        or {name: Path(path).resolve() for name, path in paths} != expected
        or re.search(r"(?:https?://|hf://)", active, flags=re.IGNORECASE)
    ):
        raise StudioError("local-speech-config-not-offline")


def pocket_health(port):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=0.5)
    try:
        connection.request("GET", "/health")
        with connection.getresponse() as response:
            return response.status == 200
    except (OSError, http.client.HTTPException):
        return False
    finally:
        connection.close()


def private_url(path, port):
    try:
        if path.stat().st_size > 1024:
            raise StudioError("invalid-private-studio-url")
        value = path.read_text(encoding="utf-8")
        # The private child creates the filename before its one small write.
        # An empty in-progress file is not a ready session.
        if not value:
            return None
        parts = urlsplit(value)
        if (
            parts.scheme != "http"
            or parts.netloc != f"127.0.0.1:{port}"
            or parts.path != "/"
            or parts.query
            or not re.fullmatch(r"[A-Za-z0-9_-]{32,256}", parts.fragment)
        ):
            raise StudioError("invalid-private-studio-url")
        return value
    except FileNotFoundError:
        return None


def start_process(command, environment, *, input_pipe=False):
    return subprocess.Popen(
        command,
        cwd=ROOT,
        env=environment,
        stdin=subprocess.PIPE if input_pipe else subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def stop_process(child, *, cooperative=False, timeout=10):
    if child is None:
        return
    if child.stdin is not None and not child.stdin.closed:
        child.stdin.close()
    if child.poll() is None:
        if not cooperative:
            child.terminate()
        try:
            child.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait(timeout=5)


def watch_stop(stop_file, stop, finished):
    while not finished.wait(0.2):
        if stop_file.exists():
            stop.set()
            return


def probe_with_stop(probe, config, key, stop, model, cancellation):
    """A stop request or owned model exit cancels even a blocked warm probe."""
    finished = threading.Event()

    def watch():
        while not finished.wait(0.2):
            if stop.is_set() or model.poll() is not None:
                cancellation.cancel()
                return

    watcher = threading.Thread(target=watch, name="studio-probe-stop", daemon=True)
    watcher.start()
    try:
        return probe(config, key, cancellation)
    finally:
        finished.set()
        watcher.join(1)


@contextmanager
def preparation_page(args, stop, report):
    """Same-device progress only, with no credentials, profile data or work."""
    from flash_trial_startup import StartupProgress

    path_arg = getattr(args, "startup_url_file", None)
    if path_arg is not None and (args.open_browser or args.reconnect_google):
        raise StudioError("private-startup-file-is-headless-proof-only")
    if not args.open_browser and path_arg is None or args.reconnect_google:
        # Preserve the existing explicit Google consent/reconnect interaction.
        yield None
        return
    path = private_file(path_arg) if path_arg is not None else None
    if path is not None and any(
        path == other.resolve()
        for other in (args.url_file, args.stop_file, args.report_file)
        if other is not None
    ):
        raise StudioError("distinct-studio-output-paths-required")
    progress = StartupProgress(stop, variant="offline" if args.owner_offline else "studio")
    created = False
    with ExitStack() as resources:
        try:
            start_url = resources.enter_context(progress.serve())
            if path is not None:
                with path.open("x", encoding="ascii") as stream:
                    stream.write(start_url)
                created = True
            else:
                import webbrowser

                try:
                    opened = webbrowser.open(start_url, new=1, autoraise=True)
                except (OSError, webbrowser.Error):
                    opened = False
                if not opened:
                    resources.close()
                    report["preparation_screen"] = "browser-not-opened"
                    yield None
                    return
            report["preparation_screen"] = "private-loopback"
            yield progress
        finally:
            resources.close()
            if created:
                path.unlink(missing_ok=True)
                report["startup_url_retired"] = not path.exists()
            if progress.port is not None:
                report["preparation_port_closed"] = socket_closed(progress.port)
                if not report["preparation_port_closed"]:
                    raise StudioError("private-preparation-port-not-closed")


def launch(args, stop, report):
    from imperium.pilot.local_speech import LocalSpeechError, PocketSpeech
    from imperium.pilot.model_readiness import synthetic_probe
    from imperium.pilot.model_runtime import WindowsLifetime, model_health, model_slot_idle
    from imperium.pilot.reasoning import Cancellation
    from imperium.pilot.supervision import RuntimeLock

    if sys.platform != "win32":
        raise StudioError("installed-studio-runtime-requires-windows")
    if any(importlib.util.find_spec(name) is None for name in ("websockets", "vosk")):
        raise StudioError("voice-lab-python-dependencies-unavailable")
    started = time.monotonic()
    with ExitStack() as guards:
        guard = RuntimeLock(STUDIO / "studio.lock")
        if not guard.claim():
            raise StudioError("another-owned-studio-is-running")
        guards.callback(guard.close)
        check_model_mode(args)
        progress = guards.enter_context(preparation_page(args, stop, report))

        def stage(phase):
            if stop.is_set() or progress is not None and not progress.update(phase):
                raise StudioStopped

        stage("prepare")
        if args.prefer_warm_model:
            report["model_preference"] = "verified-warm-selected" if args.warm_model else "cold-no-warm-host"
        run_directory = STUDIO / "runs" / uuid4().hex
        run_directory.mkdir(parents=True, exist_ok=False)
        state, account, owner = profile_state(args, run_directory, guards)
        review_config, review_environment = owner_review_settings(args, state)
        if args.reconnect_google:
            prepare_owner_reconnect(args, state, account, review_config, report)
            started = time.monotonic()
        if stop.is_set():
            raise StudioStopped
        url_file = private_file(args.url_file or run_directory / "session.url")
        stop_file = private_file(args.stop_file or run_directory / "stop.request")
        if len({url_file, stop_file, args.report_file.resolve() if args.report_file else None}) != 3:
            raise StudioError("distinct-studio-output-paths-required")
        finished = threading.Event()
        stop_watcher = threading.Thread(target=watch_stop, args=(stop_file, stop, finished), daemon=True)
        stop_watcher.start()
        guards.callback(stop_watcher.join, 1)
        guards.callback(finished.set)
        if not args.no_expressive_speech:
            validate_pocket(stop)
        if stop.is_set():
            raise StudioStopped
        stage("model")
        lease = None

        def release_lease():
            if lease is not None and not lease.closed:
                report["warm_lease_liveness"] = lease.liveness_snapshot()
                report["warm_lease_reset_confirmed"] = lease.close()

        if args.warm_model:
            lease_start = time.monotonic()
            lease = acquire_model_lease(args, run_directory / "model-state", stop)
            guards.callback(release_lease)
            model_port, key = lease.port, lease.key
            speech_port, voice_port = ports(2)
            report["warm_lease_acquire_ms"] = round((time.monotonic() - lease_start) * 1000)
        else:
            model_port, speech_port, voice_port = ports()
            key = secrets.token_urlsafe(36)
        environment = isolated_environment(key)
        python, child_environment = python_executable(environment)
        voice_environment = voice_child_environment(args, child_environment, review_environment)
        report.update(
            mode="owner-offline"
            if args.owner_offline
            else "owner-local-review"
            if args.owner_local_review
            else "owner-preview"
            if owner
            else "local-profile",
            external_execution=bool(args.owner_local_review and review_config),
            provider_workers_started=0,
            spend=0,
            model_device=args.device,
            model_mode="warm-lease" if lease is not None else "cold-owned",
            asr_final_review_requested=args.asr_final_review,
            expressive_speech_mode="system-installed"
            if args.no_expressive_speech
            else ("pocket-int8-trial" if args.quantize_speech else "pocket-default"),
            ports_closed=False,
        )
        unowned_ports = (
            (speech_port, voice_port) if lease is not None else (model_port, speech_port, voice_port)
        )
        if not all(socket_closed(port) for port in unowned_ports):
            raise StudioError("selected-loopback-port-unavailable")
        config = model_configuration(
            run_directory / "model-state", model_port, args.threads, args.context_size, args.device
        )
        if lease is None and args.prefer_warm_model:
            from studio_public_startup_seed import stage_public_seed

            seed_started = time.monotonic()
            report["public_startup_seed"], seed_path = stage_public_seed(config, PRIVATE, stop)
            report["public_startup_seed"]["elapsed_ms"] = round((time.monotonic() - seed_started) * 1000)
            if seed_path is not None:
                # This isolated per-launch copy is never a persistent owner
                # cache. The model wrapper verifies it and deletes its own
                # staging copy. Retire ours even when startup is cancelled.
                guards.callback(seed_path.unlink, missing_ok=True)
        model_config = run_directory / "model.json"
        model_config.write_text(json.dumps(config), encoding="utf-8")
        voice_config = run_directory / "voice.json"
        # The protected Google setting is present only for explicit reviewed
        # owner work. The model and renderer receive neither this configuration
        # nor the credential. This launcher starts no dispatch workers.
        voice_config.write_text(
            json.dumps(config | {"state_directory": str(state)} | review_config), encoding="utf-8"
        )
        if stop.is_set():
            raise StudioStopped
        lifetime = WindowsLifetime()
        model, speech, voice = lease, None, None
        try:
            if lease is None:
                model = start_process(
                    [
                        python,
                        "-m",
                        "imperium.pilot.cli",
                        "--config",
                        str(model_config),
                        "model-run",
                        "--supervised",
                    ],
                    child_environment,
                    input_pipe=True,
                )
                print(
                    f"Starting pinned local Qwen {args.device} runtime (no external provider access).",
                    flush=True,
                )
            else:
                print("Using an explicitly leased, authenticated warm local model.", flush=True)
            def ready_transport():
                health = model_health(config, environment=environment)
                return health if health["ready"] else None

            transport = wait_until(
                ready_transport,
                [model],
                stop,
                10 if lease is not None else 180,
                "local-model-not-ready",
            )
            stage("check")
            report["model_transport_ms"] = round((time.monotonic() - started) * 1000)
            if report.get("public_startup_seed", {}).get("state") == "staged":
                report["public_startup_seed"]["restore"] = (
                    transport.get("startup_cache", "unverified") if type(transport) is dict else "unverified"
                )
            if lease is None:
                # One real, validated no-action inference, not just an open port.
                cancellation = Cancellation()
                if stop.is_set():
                    raise StudioStopped
                probe_start = time.monotonic()
                try:
                    report["model_probe"] = probe_with_stop(
                        synthetic_probe, config, key, stop, model, cancellation
                    )
                except Exception:
                    if stop.is_set():
                        raise StudioStopped from None
                    raise
                report["model_probe_ms"] = round((time.monotonic() - probe_start) * 1000)
            else:
                # The same host already validated one actual no-action
                # inference, and the native slot was erased before leasing.
                # Verify fresh lease health and idle slot, rather than lying
                # that a second synthetic inference ran during this join.
                wait_until(
                    lambda: model_slot_idle(config, environment=environment),
                    [model],
                    stop,
                    8,
                    "warm-model-idle-slot-unverified",
                )
                report["warm_lease_preflight"] = {
                    "authenticated_transport": True,
                    "idle_slot": True,
                    "inference_probe": "reused-same-owned-host-proof",
                }
            stage("audio")
            if not args.no_expressive_speech:
                speech = start_process(
                    [
                        str(POCKET_EXE),
                        "serve",
                        "--host",
                        "127.0.0.1",
                        "--port",
                        str(speech_port),
                        "--config",
                        str(POCKET_CONFIG),
                        "--default-voice",
                        str(POCKET_VOICE),
                        *(["--quantize"] if args.quantize_speech else []),
                    ],
                    isolated_environment(),
                )
                wait_until(
                    lambda: pocket_health(speech_port), [model, speech], stop, 45, "local-speech-not-ready"
                )
                speech_start = time.monotonic()
                try:
                    rendered = PocketSpeech(speech_port).render("Ready.", current=lambda: not stop.is_set())
                except LocalSpeechError:
                    if stop.is_set():
                        raise StudioStopped from None
                    raise
                if stop.is_set():
                    raise StudioStopped
                with wave.open(BytesIO(rendered)) as sample:
                    report["speech_probe"] = {
                        "sample_rate": sample.getframerate(),
                        "frames": sample.getnframes(),
                        "elapsed_ms": round((time.monotonic() - speech_start) * 1000),
                    }
            command = [
                python,
                "-m",
                "imperium.pilot.local_voice",
                "--config",
                str(voice_config),
                "--account",
                account,
                "--port",
                str(voice_port),
                "--minutes",
                str(args.minutes),
                "--asr-model",
                str(VOSK),
                "--url-file",
                str(url_file),
                "--stop-file",
                str(stop_file),
            ]
            command += voice_child_options(args, owner, speech_port if speech is not None else None)
            if stop.is_set():
                raise StudioStopped
            voice = start_process(command, voice_environment)
            children = [model, voice] + ([speech] if speech is not None else [])
            link = wait_until(
                lambda: private_url(url_file, voice_port),
                children,
                stop,
                45,
                "shared-browser-studio-not-ready",
            )
            if progress is not None and not progress.handoff(link):
                raise StudioStopped
            report["launch_ms"] = round((time.monotonic() - started) * 1000)
            report["ready"] = True
            # The browser credential lives in its one-time file, never in
            # process stdout/stderr or the readiness journal.
            if args.open_browser and progress is not None:
                print("Private Studio is ready in the preparation page.", flush=True)
            elif args.open_browser:
                import webbrowser

                try:
                    opened = webbrowser.open(link, new=1, autoraise=True)
                except (OSError, webbrowser.Error):
                    opened = False
                if opened:
                    print("Private Studio opened in your browser.", flush=True)
                else:
                    print(f"Open the private Studio URL from: {url_file}", flush=True)
            else:
                print(f"Private Studio session URL file: {url_file}", flush=True)
            print(f"Stop request file: {stop_file}", flush=True)
            print(
                "Local voice and text; no live provider worker. Session link expires on server exit.",
                flush=True,
            )
            if args.quantize_speech:
                print(
                    "Experimental local int8 voice trial; launch without --quantize-speech to restore default.",
                    flush=True,
                )
            speech_failed = False
            while not stop.wait(0.2):
                if voice.poll() is not None:
                    if voice.returncode:
                        raise StudioError("shared-browser-studio-exited")
                    break
                if model is None or model.poll() is not None:
                    raise StudioError("local-model-exited")
                if speech is not None and not speech_failed and speech.poll() is not None:
                    speech_failed = True
                    report["speech_sidecar_exited"] = True
                    print(
                        "Expressive renderer unavailable; Studio retains installed-voice fallback.",
                        flush=True,
                    )
                    # No automatic renderer restart or duplicate inference.
                if stop_file.exists():
                    break
        finally:
            try:
                if voice is not None and voice.poll() is None:
                    stop_file.touch(exist_ok=True)
                stop_process(voice, cooperative=True, timeout=12)
                stop_process(speech)
                if lease is None:
                    stop_process(model, cooperative=True, timeout=12)
                else:
                    release_lease()
            finally:
                # Only disarm the process job if all owned handles and private
                # listeners are demonstrably closed. Crash remains kill-on-close.
                roles = {
                    "model-lease" if lease is not None else "model": (model, model_port),
                    "speech": (speech, speech_port),
                    "browser-voice": (voice, voice_port),
                }
                report["child_reap_status"] = {
                    role: "not-started"
                    if child is None
                    else "reaped"
                    if child.poll() is not None
                    else "still-running"
                    for role, (child, _) in roles.items()
                }
                report["children_reaped"] = all(
                    status != "still-running" for status in report["child_reap_status"].values()
                )
                if report["children_reaped"]:
                    cleanup = confirm_port_cleanup(
                        {role: port if child is not None else None for role, (child, port) in roles.items()}
                    )
                    report["port_cleanup"] = cleanup
                    report["ports_closed"] = cleanup["closed"]
                else:
                    report["port_cleanup"] = {
                        "closed": False,
                        "reason": "owned-child-not-reaped",
                        "roles": {},
                    }
                    report["ports_closed"] = False
                if report["ports_closed"] and report["children_reaped"]:
                    lifetime.close()
                else:
                    raise StudioError("owned-studio-cleanup-unverified")
                if voice is not None:
                    # Normal BrowserVoiceLab shutdown owns deletion. Only a
                    # forced shutdown with a matching session URL needs cleanup.
                    try:
                        if private_url(url_file, voice_port):
                            url_file.unlink(missing_ok=True)
                    except StudioError:
                        pass
                stop_file.unlink(missing_ok=True)
                if lease is not None and not report.get("warm_lease_reset_confirmed"):
                    raise StudioError("warm-model-lease-reset-unverified")


def main(argv=None):
    from imperium.pilot.contracts import ProviderError
    from imperium.pilot.lifecycle import stop_event

    args = parser().parse_args(argv)
    report: dict[str, Any] = {"ready": False, "spend": 0}
    report_path = None
    try:
        if args.report_file:
            report_path = private_file(args.report_file)
        with stop_event() as stop:
            launch(args, stop, report)
        report["outcome"] = "stopped"
        return 0
    except StudioStopped:
        report["outcome"] = "stopped"
        return 0
    except (StudioError, OSError, ValueError, RuntimeError, ProviderError) as exc:
        # Only controlled error codes are shown. Native/SQLite/HTTP error
        # strings can include private paths, data, or connection details.
        code = str(exc) if isinstance(exc, StudioError) else "local-studio-startup-or-runtime-failure"
        report["outcome"] = code
        print(f"Studio stopped: {code}", file=sys.stderr, flush=True)
        return 2
    finally:
        if report_path is not None:
            with report_path.open("x", encoding="utf-8") as stream:
                json.dump(report, stream, indent=2)


if __name__ == "__main__":
    raise SystemExit(main())
