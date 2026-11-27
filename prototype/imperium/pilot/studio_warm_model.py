"""Bounded local-only warm model leases, separate from any owner data or provider.

The supervisor owns the native process/key. An explicitly started Studio can
claim one fresh restricted gateway using a per-join key. Files contain only
redacted status or a transient CurrentUser-protected ephemeral local key.
Old gateways are closed and the native slot is logically erased before any
new join. A failed drain/reset retires the whole warm process.
"""

import base64
from contextlib import suppress
import ctypes
from ctypes import wintypes
import errno
import hashlib
import http.client
from http.server import ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
import re
import secrets
import socket
import stat
import threading
import time
from uuid import uuid4

from .model_gateway import ModelGateway
from .model_runtime import model_slot_idle, read_model_runtime
from .supervision import RuntimeLock, lock_held


MAX_HOST_MINUTES = 180
MAX_LEASE_MINUTES = 30
LEASE_SETUP_GRACE = 90
STATUS_TTL = 5.0
JOIN_TIMEOUT = 20.0
RESET_TIMEOUT = 15.0
MAX_FILE = 8192
_ID = re.compile(r"[a-f0-9]{32}\Z")
_RECIPE = re.compile(r"[a-f0-9]{64}\Z")
_KEY = re.compile(r"[A-Za-z0-9_-]{48}\Z")


class WarmModelError(Exception):
    """A fixed safe lifecycle category, not a native or private-path error."""


def _is_id(value):
    return type(value) is str and bool(_ID.fullmatch(value))


def _is_recipe(value):
    return type(value) is str and bool(_RECIPE.fullmatch(value))


def _is_time(value):
    return type(value) in (int, float) and math.isfinite(value)


def _is_port(value):
    return type(value) is int and 1 <= value <= 65535


def recipe_fingerprint(config):
    """Bind the exact native artifact/recipe, not a port or private state path."""
    spec = read_model_runtime(config)
    if spec is None or "startup_cache" in spec:
        raise WarmModelError("warm-model-requires-no-saved-cache")
    binding = {key: value for key, value in spec.items() if key != "port"}
    return hashlib.sha256(json.dumps(binding, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _safe_existing(path):
    try:
        info = path.lstat()
        if path.is_symlink() or getattr(info, "st_file_attributes", 0) & 0x400:
            return False
        return True
    except OSError:
        return False


def _unique(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError
    return value


def _read(path):
    if not _safe_existing(path) or not path.is_file():
        return None
    try:
        with path.open("rb") as stream:
            raw = stream.read(MAX_FILE + 1)
        if len(raw) > MAX_FILE:
            return None
        value = json.loads(raw, object_pairs_hook=_unique)
        return value if type(value) is dict else None
    except (OSError, ValueError, UnicodeError, RecursionError):
        return None


def _write(path, data):
    if (
        not _safe_existing(path.parent)
        or not path.parent.is_dir()
        or (path.exists() and not _safe_existing(path))
    ):
        raise WarmModelError("warm-model-private-state-unavailable")
    body = json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    if len(body) > MAX_FILE:
        raise WarmModelError("warm-model-private-state-invalid")
    temporary = path.with_name(path.name + "." + uuid4().hex + ".tmp")
    try:
        with temporary.open("xb") as stream:
            stream.write(body)
        # An ordinary brief Windows read-sharing collision is recoverable.
        for attempt in range(11):
            try:
                temporary.replace(path)
                return
            except PermissionError as exc:
                if os.name != "nt" or exc.winerror not in (5, 32) or attempt == 10:
                    raise
                time.sleep(0.02)
    except OSError:
        raise WarmModelError("warm-model-private-state-unavailable") from None
    finally:
        with suppress(OSError):
            temporary.unlink(missing_ok=True)


def warm_host_active(root):
    root = Path(root)
    lock = root / "supervisor.lock"
    return bool(
        root.is_dir()
        and _safe_existing(root)
        and (not lock.exists() or _safe_existing(lock))
        and lock_held(lock)
    )


def _status_read_failure(error):
    # A held supervisor can replace its descriptor between stat/open. Windows
    # ordinary file readers also briefly conflict with replacement sharing.
    # These are observation failures, not new heartbeat evidence. On Windows
    # the built-in file open can expose only errno.EACCES (no winerror).
    if isinstance(error, FileNotFoundError) or (
        os.name == "nt"
        and isinstance(error, PermissionError)
        and (
            getattr(error, "winerror", None) in {5, 32, 33}
            or getattr(error, "winerror", None) is None
            and error.errno == errno.EACCES
        )
    ):
        return "status-read-transient"
    return "status-read-unavailable"


def _read_status(path):
    """Distinguish a bounded I/O miss from invalid or unsafe status bytes."""
    try:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            return None, "status-invalid"
        with path.open("rb") as stream:
            raw = stream.read(MAX_FILE + 1)
    except OSError as error:
        return None, _status_read_failure(error)
    if len(raw) > MAX_FILE:
        return None, "status-invalid"
    try:
        value = json.loads(raw, object_pairs_hook=_unique)
        if type(value) is not dict:
            return None, "status-invalid"
        return value, None
    except (ValueError, UnicodeError, RecursionError):
        return None, "status-invalid"


def _unavailable_status(active, reason):
    return {"active": active, "fresh": False, "phase": "unavailable", "reason": reason}


def warm_status(root, *, now=None):
    """Redacted, held-lock and fresh-heartbeat status; never a trusted PID.

    Only a positive held-lock observation can accompany a transient status
    read. A known host loss or an unverified lock is never cached as held.
    """
    root = Path(root)
    try:
        active = warm_host_active(root)
    except OSError:
        return _unavailable_status(False, "host-lock-unavailable")
    if not active:
        return _unavailable_status(False, "host-inactive")
    data, read_failure = _read_status(root / "status.json")
    if read_failure is not None:
        return _unavailable_status(True, read_failure)
    now = time.time() if now is None else now
    phase = data.get("phase") if data else None
    fields = {"instance", "recipe", "phase", "updated_at", "expires_at", "last_released"}
    if phase == "leased":
        fields |= {"lease_id", "port", "lease_expires_at"}
    if (
        data is None
        or set(data) != fields
        or not _is_time(now)
        or not _is_id(data.get("instance"))
        or not _is_recipe(data.get("recipe"))
        or not _is_time(data.get("updated_at"))
        or not _is_time(data.get("expires_at"))
        or type(phase) is not str
        or phase not in {"loading", "ready", "leased", "resetting", "unavailable"}
        or data["last_released"] is not None
        and not _is_id(data["last_released"])
        or phase == "leased"
        and (
            not _is_id(data["lease_id"])
            or not _is_port(data["port"])
            or not _is_time(data["lease_expires_at"])
            or data["lease_expires_at"] > data["expires_at"]
            or data["last_released"] == data["lease_id"]
        )
    ):
        return _unavailable_status(True, "status-invalid")
    if data["expires_at"] <= now:
        return _unavailable_status(True, "host-expired")
    if now < data["updated_at"]:
        return _unavailable_status(True, "heartbeat-future")
    if now - data["updated_at"] > STATUS_TTL:
        return _unavailable_status(True, "heartbeat-stale")
    if phase == "unavailable":
        return _unavailable_status(True, "host-unavailable")
    if phase == "leased" and data["lease_expires_at"] <= now:
        return _unavailable_status(True, "lease-expired")
    return data | {"active": active, "fresh": True}


def request_host_stop(root):
    """Publish an instance-bound local stop; never trust a PID/kill by name."""
    root = Path(root)
    data = _read(root / "status.json") if warm_host_active(root) else None
    if data is None or not _is_id(data.get("instance")):
        return False
    directory = root / data["instance"]
    if not _safe_existing(directory) or not directory.is_dir():
        return False
    _write(directory / "stop.json", {"instance": data["instance"]})
    return True


class _Blob(ctypes.Structure):
    _fields_ = [("length", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_ubyte))]


def _protect(data, instance, lease, *, decrypt=False):
    """CurrentUser DPAPI for the generated local lease key only."""
    if os.name != "nt" or not _is_id(instance) or not _is_id(lease) or not 1 <= len(data) <= 4096:
        raise WarmModelError("warm-model-local-key-unavailable")
    entropy = ("VANCE warm model lease v1:" + instance + ":" + lease).encode("ascii")
    source = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    extra = (ctypes.c_ubyte * len(entropy)).from_buffer_copy(entropy)
    inp, context, out = _Blob(len(data), source), _Blob(len(entropy), extra), _Blob()
    kernel, crypto = (
        ctypes.WinDLL("kernel32", use_last_error=True),
        ctypes.WinDLL("crypt32", use_last_error=True),
    )
    kernel.LocalFree.argtypes = (ctypes.c_void_p,)
    kernel.LocalFree.restype = ctypes.c_void_p
    fn = crypto.CryptUnprotectData if decrypt else crypto.CryptProtectData
    fn.argtypes = (
        ctypes.POINTER(_Blob),
        ctypes.c_void_p if decrypt else wintypes.LPCWSTR,
        ctypes.POINTER(_Blob),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(_Blob),
    )
    fn.restype = wintypes.BOOL
    try:
        if not fn(ctypes.byref(inp), None, ctypes.byref(context), None, None, 0x1, ctypes.byref(out)):
            raise WarmModelError("warm-model-local-key-unavailable")
        if not 1 <= out.length <= 4096:
            raise WarmModelError("warm-model-local-key-unavailable")
        return ctypes.string_at(out.data, out.length)
    finally:
        ctypes.memset(source, 0, len(data))
        if out.data:
            ctypes.memset(out.data, 0, out.length)
            kernel.LocalFree(out.data)


def seal_key(key, instance, lease):
    if type(key) is not str or not _KEY.fullmatch(key):
        raise WarmModelError("warm-model-local-key-invalid")
    return base64.b64encode(_protect(key.encode("ascii"), instance, lease)).decode("ascii")


def open_key(sealed, instance, lease):
    try:
        if type(sealed) is not str or not 1 <= len(sealed) <= 6000:
            raise ValueError
        raw = base64.b64decode(sealed, validate=True)
        key = _protect(raw, instance, lease, decrypt=True).decode("ascii")
        if not _KEY.fullmatch(key):
            raise ValueError
        return key
    except (ValueError, UnicodeError, OSError, TypeError):
        raise WarmModelError("warm-model-local-key-invalid") from None


class LeaseGateway(ModelGateway):
    """One restricted gateway whose accepted sockets can be fenced and drained."""

    def __init__(self, client_key, native_key, alias, native_port):
        self._gate = threading.Lock()
        self._revoked = False
        self._accepted = set()
        super().__init__(0, client_key, native_key, alias)
        self.native_port = native_port
        self.port = self.server_address[1]
        self._thread = threading.Thread(
            target=self.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        )
        self._thread.start()

    def process_request(self, request, address):
        with self._gate:
            if self._revoked or not self.requests_in_flight.acquire(blocking=False):
                self.shutdown_request(request)
                return
            self._accepted.add(request)
        try:
            ThreadingHTTPServer.process_request(self, request, address)
        except BaseException:
            with self._gate:
                self._accepted.discard(request)
            self.requests_in_flight.release()
            raise

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            with self._gate:
                self._accepted.discard(request)

    def alive(self):
        return self._thread.is_alive() and not self._revoked

    def revoke(self, *, timeout=5.0):
        """Close the old client endpoint and active requests before slot reset."""
        with self._gate:
            self._revoked = True
            accepted = list(self._accepted)
        for connection in accepted:
            with suppress(OSError):
                connection.shutdown(socket.SHUT_RDWR)
        deadline = time.monotonic() + timeout
        if self._thread.is_alive():
            stopping = threading.Thread(target=self.shutdown, daemon=True)
            stopping.start()
            stopping.join(timeout=timeout)
            self._thread.join(timeout=max(0.0, deadline - time.monotonic()))
        self.server_close()
        while time.monotonic() < deadline:
            with self._gate:
                if not self._accepted and not self._thread.is_alive():
                    return True
            time.sleep(0.025)
        return False


def erase_native_slot(config, key, *, stop, alive, seconds=RESET_TIMEOUT, evidence=None):
    """Wait for one owned idle slot, then logically erase it with native auth."""
    spec = read_model_runtime(config)
    if spec is None or "startup_cache" in spec or not _KEY.fullmatch(key):
        return False
    environment = {"VANCE_LOCAL_MODEL_KEY": key}
    deadline = time.monotonic() + seconds
    while not stop.is_set() and alive() and time.monotonic() < deadline:
        if model_slot_idle(config, environment=environment):
            break
        stop.wait(0.1)
    else:
        return False
    if stop.is_set() or not alive():
        return False
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        return False
    connection = http.client.HTTPConnection("127.0.0.1", spec["port"], timeout=min(3.0, remaining))
    try:
        connection.request(
            "POST",
            "/slots/0?action=erase",
            "{}",
            headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
        )
        with connection.getresponse() as response:
            if response.status != 200:
                return False
            raw = response.read(4097)
        if len(raw) > 4096:
            return False
        result = json.loads(raw, object_pairs_hook=_unique)
        verified = bool(
            type(result) is dict
            and type(result.get("id_slot")) is int
            and result["id_slot"] == 0
            and type(result.get("n_erased")) is int
            and 0 <= result["n_erased"] <= spec["context_size"]
            and not stop.is_set()
            and alive()
            and time.monotonic() < deadline
            and model_slot_idle(config, environment=environment)
        )
        if verified and evidence is not None:
            evidence.update(id_slot=0, n_erased=result["n_erased"], idle_after=True)
        return verified
    except (OSError, ValueError, RecursionError, http.client.HTTPException):
        return False
    finally:
        connection.close()


class WarmBroker:
    """Supervisor-owned single-lease state machine.

    The caller holds the host lock and owns the native process. The broker
    receives no account settings or provider data. Reset failure is terminal.
    """

    def __init__(
        self,
        root,
        instance,
        recipe,
        expires_at,
        native_port,
        native_key,
        alias,
        *,
        healthy,
        alive,
        reset,
        clock=time.time,
        monotonic=time.monotonic,
    ):
        self.root, self.instance, self.recipe = Path(root), instance, recipe
        self.directory = self.root / instance
        self.expires_at, self.native_port, self.native_key, self.alias = (
            expires_at,
            native_port,
            native_key,
            alias,
        )
        self.healthy, self.alive, self.reset, self.clock = healthy, alive, reset, clock
        self.monotonic = monotonic
        self.gateway = None
        self.lease_id = None
        self.lease_expires = None
        self.lease_deadline = None
        self.last_released = None
        self.fault = False
        self._failed_gateway = None
        self._unhealthy_since = None

    def publish(self, phase):
        data = {
            "instance": self.instance,
            "recipe": self.recipe,
            "phase": phase,
            "updated_at": self.clock(),
            "expires_at": self.expires_at,
            "last_released": self.last_released,
        }
        if phase == "leased" and self.gateway is not None:
            data.update(lease_id=self.lease_id, port=self.gateway.port, lease_expires_at=self.lease_expires)
        _write(self.root / "status.json", data)

    def _request(self):
        data = _read(self.directory / "request.json")
        if (
            data is None
            or set(data) != {"instance", "recipe", "lease_id", "minutes", "created_at", "sealed_key"}
            or data.get("instance") != self.instance
            or data.get("recipe") != self.recipe
            or not _is_id(data.get("lease_id"))
            or type(data.get("minutes")) is not int
            or not 1 <= data["minutes"] <= MAX_LEASE_MINUTES
            or not _is_time(data.get("created_at"))
        ):
            return None
        return data

    def _released(self):
        release = _read(self.directory / "release.json")
        return release == {"instance": self.instance, "lease_id": self.lease_id}

    def retire(self, *, reset=True):
        if self.gateway is None:
            if self._failed_gateway is not None:
                if not self._failed_gateway.revoke():
                    return False
                self._failed_gateway = None
            return True
        # Losing a status file must never skip closing an existing transport.
        with suppress(WarmModelError, OSError):
            self.publish("resetting")
        lease_id, gateway = self.lease_id, self.gateway
        self.gateway = self.lease_id = self.lease_expires = None
        self.lease_deadline = None
        # Never admit another client unless both transport drain and the
        # native erase proof succeeded. On failure the host terminates model.
        drained = gateway.revoke()
        if not drained:
            self._failed_gateway = gateway
        if not drained or reset and not self.reset():
            self.fault = True
            self.publish("unavailable")
            return False
        self.last_released = lease_id
        # A crashed joiner leaves an encrypted request behind. Remove it
        # only under an exclusive join lock, never a replacement request.
        join_lock = self.directory / "join.lock"
        cleanup = RuntimeLock(join_lock)
        if (
            _safe_existing(self.directory)
            and (not join_lock.exists() or _safe_existing(join_lock))
            and cleanup.acquire()
        ):
            try:
                request = self._request()
                if request is not None and request["lease_id"] == lease_id:
                    with suppress(OSError):
                        (self.directory / "request.json").unlink()
            finally:
                cleanup.close()
        self.publish("ready" if reset else "unavailable")
        return True

    def tick(self):
        if self.fault or not self.alive() or self.clock() >= self.expires_at:
            return False
        join_lock = self.directory / "join.lock"
        if not _safe_existing(self.directory) or (join_lock.exists() and not _safe_existing(join_lock)):
            self.fault = True
            return False
        request = self._request()
        joined = lock_held(join_lock)
        if self.gateway is not None:
            if (
                not joined
                or request is None
                or request["lease_id"] != self.lease_id
                or self._released()
                or self.clock() >= self.lease_expires
                or self.monotonic() >= self.lease_deadline
                or not self.gateway.alive()
            ):
                if not self.retire():
                    return False
                # A new request can claim on the next fresh iteration only.
                return True
            self.publish("leased")
            return True
        if not self.healthy():
            if self._unhealthy_since is None:
                self._unhealthy_since = self.monotonic()
            if self.monotonic() - self._unhealthy_since > 10:
                self.fault = True
                return False
            self.publish("loading")
            return True
        self._unhealthy_since = None
        self.publish("ready")
        now = self.clock()
        if (
            not joined
            or request is None
            or request["lease_id"] == self.last_released
            or not 0 <= now - request["created_at"] <= JOIN_TIMEOUT
            or now + request["minutes"] * 60 + LEASE_SETUP_GRACE > self.expires_at
        ):
            return True
        # A release that won the acquisition race cannot be admitted later.
        if _read(self.directory / "release.json") == {
            "instance": self.instance,
            "lease_id": request["lease_id"],
        }:
            return True
        try:
            key = open_key(request["sealed_key"], self.instance, request["lease_id"])
        except WarmModelError:
            return True
        self.gateway = LeaseGateway(key, self.native_key, self.alias, self.native_port)
        self.lease_id = request["lease_id"]
        self.lease_expires = now + request["minutes"] * 60 + LEASE_SETUP_GRACE
        self.lease_deadline = self.monotonic() + request["minutes"] * 60 + LEASE_SETUP_GRACE
        self.publish("leased")
        return True


_STATUS_FAILURES = frozenset(
    {
        "host-inactive",
        "host-lock-unavailable",
        "status-read-transient",
        "status-read-unavailable",
        "status-invalid",
        "heartbeat-future",
        "heartbeat-stale",
        "host-expired",
        "host-unavailable",
        "lease-expired",
    }
)


def _lease_binding(status):
    return tuple(
        status.get(key)
        for key in ("instance", "recipe", "lease_id", "port", "expires_at", "lease_expires_at")
    )


class _LeaseLiveness:
    """Observation-only continuation of an already admitted exact lease.

    No key, new grant, gateway access or broker mutation lives here. A missing
    atomic status read may retain the previous proof only within its original
    heartbeat and absolute lease deadlines, with a currently held host lock.
    """

    def __init__(self, status, *, wall, monotonic):
        if (
            status.get("active") is not True
            or status.get("fresh") is not True
            or status.get("phase") != "leased"
            or not _is_id(status.get("instance"))
            or not _is_recipe(status.get("recipe"))
            or not _is_id(status.get("lease_id"))
            or not _is_port(status.get("port"))
            or not all(
                _is_time(value)
                for value in (
                    wall,
                    monotonic,
                    status.get("expires_at"),
                    status.get("lease_expires_at"),
                    status.get("updated_at"),
                )
            )
            or not wall < status["lease_expires_at"] <= status["expires_at"]
            or not 0 <= wall - status["updated_at"] < STATUS_TTL
            or status.get("last_released") == status["lease_id"]
        ):
            raise WarmModelError("warm-model-join-invalid-status")
        self.binding = _lease_binding(status)
        self.host_expires, self.lease_expires = status["expires_at"], status["lease_expires_at"]
        self.absolute_deadline = monotonic + min(self.host_expires, self.lease_expires) - wall
        self.updated_at = status["updated_at"]
        self.heartbeat_deadline = min(
            self.absolute_deadline, monotonic + STATUS_TTL - (wall - self.updated_at)
        )
        self.observed_monotonic = monotonic
        self.reason = "fresh-binding"
        self.terminal = False
        self.transient_observations = 0
        self.recoveries = 0

    def _stop(self, reason):
        self.terminal = True
        self.reason = reason
        return False

    def observe(self, status, *, wall, monotonic):
        if self.terminal:
            return False
        if not _is_time(wall) or not _is_time(monotonic) or monotonic < self.observed_monotonic:
            return self._stop("clock-invalid")
        self.observed_monotonic = monotonic
        if wall >= min(self.host_expires, self.lease_expires) or monotonic >= self.absolute_deadline:
            return self._stop("lease-expired")
        reason = status.get("reason")
        if status.get("active") is not True:
            return self._stop(
                reason if reason in {"host-inactive", "host-lock-unavailable"} else "host-inactive"
            )
        if status.get("fresh") is True:
            if status.get("phase") != "leased":
                return self._stop("lease-phase-changed")
            if _lease_binding(status) != self.binding or status.get("last_released") == self.binding[2]:
                return self._stop("lease-binding-changed")
            updated_at = status.get("updated_at")
            if not _is_time(updated_at) or updated_at < self.updated_at:
                return self._stop("heartbeat-regressed")
            age = wall - updated_at
            if age < 0:
                return self._stop("heartbeat-future")
            if age >= STATUS_TTL:
                return self._stop("heartbeat-stale")
            deadline = min(self.absolute_deadline, monotonic + STATUS_TTL - age)
            # A repeated descriptor is not a new heartbeat and cannot extend a
            # proof, including when the wall clock has moved backward.
            if updated_at > self.updated_at:
                self.updated_at = updated_at
                self.heartbeat_deadline = deadline
            else:
                self.heartbeat_deadline = min(self.heartbeat_deadline, deadline)
            if monotonic >= self.heartbeat_deadline:
                return self._stop("heartbeat-stale")
            if self.reason == "status-read-transient":
                self.recoveries += 1
            self.reason = "fresh-binding"
            return True
        if reason == "status-read-transient":
            if not 0 <= wall - self.updated_at < STATUS_TTL or monotonic >= self.heartbeat_deadline:
                return self._stop("status-proof-expired")
            self.transient_observations += 1
            self.reason = "status-read-transient"
            return True
        return self._stop(
            reason if isinstance(reason, str) and reason in _STATUS_FAILURES else "status-invalid"
        )

    def snapshot(self):
        return {
            "state": "terminal"
            if self.terminal
            else "degraded"
            if self.reason == "status-read-transient"
            else "active",
            "reason": self.reason,
            "transient_observations": self.transient_observations,
            "recoveries": self.recoveries,
        }


class WarmLease:
    """A Studio-owned lease handle; never owns or kills the native process."""

    def __init__(self, root, recipe, minutes, *, timeout=JOIN_TIMEOUT, stop=None):
        self.root = Path(root)
        self.lock = None
        self.port = None
        self.key = None
        self.instance = self.lease_id = self.directory = None
        self.closed = False
        self._poll_guard = threading.Lock()
        self._liveness = None
        if not _is_recipe(recipe) or type(minutes) is not int or not 1 <= minutes <= MAX_LEASE_MINUTES:
            raise WarmModelError("warm-model-join-invalid")
        snapshot = warm_status(self.root)
        if not snapshot["fresh"] or snapshot["phase"] not in {"ready", "leased", "resetting"}:
            raise WarmModelError("warm-model-not-ready")
        if snapshot["recipe"] != recipe:
            raise WarmModelError("warm-model-recipe-mismatch")
        if snapshot["expires_at"] <= time.time() + minutes * 60 + LEASE_SETUP_GRACE:
            raise WarmModelError("warm-model-lifetime-insufficient")
        self.instance, self.lease_id = snapshot["instance"], uuid4().hex
        self.directory = self.root / self.instance
        if not _safe_existing(self.directory) or not self.directory.is_dir():
            raise WarmModelError("warm-model-private-state-unavailable")
        join_lock = self.directory / "join.lock"
        if join_lock.exists() and not _safe_existing(join_lock):
            raise WarmModelError("warm-model-private-state-unavailable")
        self.lock = RuntimeLock(join_lock)
        if not self.lock.claim(timeout=0.25):
            self.lock = None
            raise WarmModelError("warm-model-already-leased")
        try:
            self.key = secrets.token_urlsafe(36)
            _write(
                self.directory / "request.json",
                {
                    "instance": self.instance,
                    "recipe": recipe,
                    "lease_id": self.lease_id,
                    "minutes": minutes,
                    "created_at": time.time(),
                    "sealed_key": seal_key(self.key, self.instance, self.lease_id),
                },
            )
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline and not (stop is not None and stop.is_set()):
                status = warm_status(self.root)
                if not status["active"] or status.get("instance") not in {None, self.instance}:
                    break
                if (
                    status["fresh"]
                    and status["phase"] == "leased"
                    and status.get("instance") == self.instance
                    and status.get("lease_id") == self.lease_id
                    and status.get("recipe") == recipe
                    and status.get("expires_at") == snapshot["expires_at"]
                    and _is_port(status.get("port"))
                    and _is_time(status.get("lease_expires_at"))
                    and status["lease_expires_at"] > time.time()
                ):
                    wall, monotonic = time.time(), time.monotonic()
                    self._liveness = _LeaseLiveness(status, wall=wall, monotonic=monotonic)
                    self.port = status["port"]
                    return
                time.sleep(0.05)
            raise WarmModelError("warm-model-join-timeout")
        except BaseException:
            self.close(wait=False)
            raise

    def poll(self):
        """Popen-style liveness without mistaking a brief read miss for exit."""
        with self._poll_guard:
            if self.closed or self.port is None or self._liveness is None or self._liveness.terminal:
                return 1
            status = warm_status(self.root)
            return None if self._liveness.observe(status, wall=time.time(), monotonic=time.monotonic()) else 1

    def liveness_snapshot(self):
        """Fixed lifecycle categories and counters; no credentials or bindings."""
        with self._poll_guard:
            if self._liveness is None:
                return {
                    "state": "not-admitted",
                    "reason": "not-admitted",
                    "transient_observations": 0,
                    "recoveries": 0,
                }
            return self._liveness.snapshot()

    def close(self, *, wait=True):
        with self._poll_guard:
            if self.closed:
                return False
            self.closed = True
        confirmed = False
        try:
            if self.lock is not None and self.directory is not None:
                _write(
                    self.directory / "release.json", {"instance": self.instance, "lease_id": self.lease_id}
                )
                deadline = (
                    time.monotonic() + JOIN_TIMEOUT if wait and self.port is not None else time.monotonic()
                )
                while time.monotonic() < deadline:
                    status = warm_status(self.root)
                    if not status["active"] or status.get("instance") not in {None, self.instance}:
                        break
                    if (
                        status["fresh"]
                        and status.get("last_released") == self.lease_id
                        and status["phase"] == "ready"
                    ):
                        confirmed = True
                        break
                    time.sleep(0.05)
        except (OSError, WarmModelError):
            pass
        finally:
            if self.lock is not None and self.directory is not None:
                # Delete only this instance's transient request, not a new join.
                request = _read(self.directory / "request.json") if _safe_existing(self.directory) else None
                if request is not None and request.get("lease_id") == self.lease_id:
                    with suppress(OSError):
                        (self.directory / "request.json").unlink()
                self.lock.close()
                self.lock = None
            self.key = None
        return confirmed
