"""Bounded private Telegram runtime using an explicitly started warm Qwen host.

Never launches a model, SMS/RCS worker or public listener. The Telegram setup
child owns the existing account worker lock. The already-running warm host
gets no bot token or provider grant credentials from this launcher.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import time
from types import SimpleNamespace

import run_shared_voice_studio as studio

from imperium.pilot.model_runtime import WindowsLifetime, model_health, model_slot_idle
from imperium.pilot.studio_warm_model import MAX_LEASE_MINUTES, WarmLease, recipe_fingerprint
from imperium.pilot.telegram_transport import TOKEN

TOKEN_ENV = "VANCE_TELEGRAM_BOT_TOKEN"
GRANT_ENV = "VANCE_TELEGRAM_ENCRYPTION_KEY"
KEY_PATTERN = re.compile(r"[A-Za-z0-9_-]{43}=\Z")


class TelegramLaunchError(RuntimeError):
    """A fixed local failure, never a credential, provider response or URL."""


def new_key_preflight(path, account):
    """Read-only proof before optional local key initialization, no provider."""
    from imperium.pilot.supervision import RuntimeLock

    state = studio.read_owner_state(path, account)
    guard = RuntimeLock(state / "runtime" / "worker.lock")
    try:
        if not guard.claim():
            raise TelegramLaunchError("existing-worker-active")
        if studio.read_owner_state(path, account) != state:
            raise TelegramLaunchError("owner-state-changed")
        database = state / "pilot.sqlite3"
        connection = sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            exists = connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='telegram_grants'"
            ).fetchone()
            if exists and connection.execute("SELECT 1 FROM telegram_grants LIMIT 1").fetchone():
                raise TelegramLaunchError("telegram-existing-grant-state")
        finally:
            connection.close()
    finally:
        guard.close()


def route_environment(inherited):
    token, key = inherited.get(TOKEN_ENV), inherited.get(GRANT_ENV)
    if (
        type(token) is not str
        or not TOKEN.fullmatch(token)
        or type(key) is not str
        or not KEY_PATTERN.fullmatch(key)
    ):
        raise TelegramLaunchError("telegram-protected-configuration-required")
    return {TOKEN_ENV: token, GRANT_ENV: key}


def project(config_path, account, state, inherited):
    """The exact existing reviewed provider projection, never carrier/OAuth settings."""
    options = SimpleNamespace(
        owner_local_review=True,
        owner_config=config_path,
        owner_account=account,
        owner_offline=False,
        reconnect_google=False,
    )
    profiles, provider_keys = studio.owner_review_settings(options, state, inherited=inherited)
    if not profiles or not all(
        type(value) is str and KEY_PATTERN.fullmatch(value) for value in provider_keys.values()
    ):
        raise TelegramLaunchError("telegram-reviewed-provider-configuration-unavailable")
    if len(set(provider_keys.values())) != len(provider_keys):
        raise TelegramLaunchError("telegram-independent-provider-keys-required")
    telegram = route_environment(inherited)
    if telegram[GRANT_ENV] in provider_keys.values():
        raise TelegramLaunchError("telegram-independent-grant-key-required")
    return profiles, provider_keys | telegram


def spawn_worker(command, environment):
    # Existing foreground terminal, no extra browser or process group. The bot
    # and model keys are child environment only, never process arguments.
    return subprocess.Popen(command, cwd=studio.ROOT, env=environment, close_fds=True)


def launch(
    args,
    *,
    inherited=None,
    warm_root=None,
    temp_root=None,
    lease_factory=WarmLease,
    health=model_health,
    idle=model_slot_idle,
    spawn=spawn_worker,
    lifetime_factory=WindowsLifetime,
    stop_child=studio.stop_process,
    clock=time.monotonic,
    sleep=time.sleep,
    stop=None,
):
    """One explicitly leased local model, one local Telegram worker, one cleanup."""
    if (
        type(args.minutes) is not int
        or not 1 <= args.minutes <= 30
        or type(args.threads) is not int
        or not 1 <= args.threads <= 16
        or args.context_size not in (2048, 4096, 8192)
        or args.device not in ("cpu", "vulkan")
    ):
        raise TelegramLaunchError("telegram-run-recipe-invalid")
    inherited = os.environ if inherited is None else inherited
    stop = threading.Event() if stop is None else stop
    state = studio.read_owner_state(args.config, args.account)
    profiles, route_keys = project(args.config, args.account, state, inherited)
    root = studio.STUDIO / "warm-model" if warm_root is None else Path(warm_root)
    private = studio.PRIVATE / "telegram-runs" if temp_root is None else Path(temp_root)
    recipe = studio.model_configuration(state, 1, args.threads, args.context_size, args.device)
    # One minute grace for join/health/exit when the host's 30-minute ceiling
    # permits it. At 30 minutes the lease can end before the full worker window.
    lease_minutes = min(MAX_LEASE_MINUTES, args.minutes + 1)
    lease = child = lifetime = None
    reset_confirmed = False
    result = 1
    try:
        if stop.is_set():
            raise TelegramLaunchError("telegram-stopped")
        lease = lease_factory(root, recipe_fingerprint(recipe), lease_minutes, stop=stop)
        config = studio.model_configuration(state, lease.port, args.threads, args.context_size, args.device)
        config.update(profiles)
        # Probe only the authenticated model lease with OS+model key. The
        # provider values are added solely to the Telegram application child.
        model_environment = studio.isolated_environment(lease.key, inherited=inherited)
        studio.wait_until(
            lambda: health(config, environment=model_environment).get("ready") is True,
            [lease],
            stop,
            8,
            "telegram-warm-model-health-unverified",
        )
        studio.wait_until(
            lambda: idle(config, environment=model_environment) is True,
            [lease],
            stop,
            8,
            "telegram-warm-model-slot-unverified",
        )
        if studio.read_owner_state(args.config, args.account) != state:
            raise TelegramLaunchError("telegram-owner-state-changed")
        if project(args.config, args.account, state, inherited) != (profiles, route_keys):
            raise TelegramLaunchError("telegram-provider-configuration-changed")
        if stop.is_set() or lease.poll() is not None:
            raise TelegramLaunchError("telegram-warm-model-lease-unavailable")
        if private.exists() and (
            private.is_symlink() or getattr(private.lstat(), "st_file_attributes", 0) & 0x400
        ):
            raise TelegramLaunchError("telegram-private-state-unavailable")
        private.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix="owner-", dir=private) as directory:
            path = Path(directory) / "runtime.json"
            path.write_text(json.dumps(config, sort_keys=True, ensure_ascii=True), encoding="utf-8")
            environment = model_environment | route_keys
            python, environment = studio.python_executable(environment)
            command = [
                python,
                "-m",
                "imperium.pilot.telegram_setup",
                "--config",
                str(path),
                "--account",
                args.account,
                "run",
                "--minutes",
                str(args.minutes),
            ]
            lifetime = lifetime_factory()
            child = spawn(command, environment)
            # Child owns the account worker lock, unlike this lease supervisor.
            deadline = clock() + args.minutes * 60 + 20
            try:
                while child.poll() is None:
                    if stop.is_set() or lease.poll() is not None or clock() >= deadline:
                        raise TelegramLaunchError("telegram-runtime-interrupted")
                    sleep(0.15)
                result = child.poll()
                if lease.poll() is not None:
                    raise TelegramLaunchError("telegram-warm-model-lease-unavailable")
            finally:
                # Reap before deleting the child config or releasing the lease.
                stop_child(child)
                child = None
                lifetime.close()
                lifetime = None
    finally:
        # If child cleanup itself failed, retain the lease/armed Windows job
        # until this supervisor exits. Never offer a model still in use to a
        # new client. Warm host independently expires and erases its slot.
        if child is None and lifetime is not None:
            lifetime.close()
            lifetime = None
        if child is None and lifetime is None and lease is not None:
            reset_confirmed = lease.close()
    if not reset_confirmed:
        raise TelegramLaunchError("telegram-warm-model-release-unverified")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--account", required=True)
    parser.add_argument("--minutes", type=int, default=15)
    parser.add_argument("--threads", type=int, default=6)
    parser.add_argument("--context-size", type=int, choices=(2048, 4096, 8192), default=4096)
    parser.add_argument("--device", choices=("cpu", "vulkan"), default="cpu")
    parser.add_argument(
        "--check-new-key",
        action="store_true",
        help="Read-only local empty-grant preflight; no warm lease or network",
    )
    args = parser.parse_args(argv)
    try:
        if args.check_new_key:
            new_key_preflight(args.config, args.account)
            return 0
        if sys.platform != "win32":
            raise TelegramLaunchError("installed-warm-model-requires-windows")
        print(
            "Using only the already-started, exact warm local model for the bounded Telegram fallback.",
            flush=True,
        )
        return launch(args)
    except KeyboardInterrupt:
        return 130
    except Exception:
        # Never print raw exceptions, configuration, account or bot IDs,
        # request URLs, tokens or private message contents.
        print(
            "Private Telegram runtime could not complete. Check existing owner state, saved route, protected keys and matching warm host. No automatic retry.",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
