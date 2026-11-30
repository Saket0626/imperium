"""One exact owner-reviewed, transient Microsoft Learn MCP public search."""

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import queue
import re
import secrets
import subprocess
import sys
import tempfile
import threading
import time

from .contracts import Evidence, ProviderError
from .learn_public_mcp_worker import approved_wheels, safe_source
from .openlibrary_public_provider import _number, _counter, _context, _iso, _time

PROVIDER = "microsoft-learn-public"
SEARCH = "microsoft.learn.docs.search"
SOURCE = "Microsoft Learn public documentation search (source references, not independently verified answers)"
RETENTION = "transient-only"
REVIEW_SECONDS = 120.0
DISPLAY_SECONDS = 120.0
MAX_SECONDS = 55.0
QUERY = re.compile(r"[A-Za-z0-9 .?()#+'_,:-]{8,240}\Z", re.ASCII)
_BLOCKED = re.compile(
    r"(?:password|secret|api[ _-]?key|access[ _-]?token|bearer|private[ _-]?key|https?:|www\.|[0-9a-f]{32,})",
    re.I,
)


def canonical_query(value):
    if (
        type(value) is not str
        or not QUERY.fullmatch(value)
        or value != value.strip()
        or _BLOCKED.search(value)
        or not any(c.isalpha() for c in value)
    ):
        raise ProviderError("invalid-arguments")
    return value


def canonical_arguments(operation, args):
    if operation != SEARCH or type(args) is not dict or set(args) != {"query"}:
        raise ProviderError("invalid-arguments")
    return {"query": canonical_query(args["query"])}


def sdk_available(root):
    try:
        return root is not None and bool(approved_wheels(root))
    except (OSError, ValueError, TypeError, RuntimeError, KeyError):
        return False


@dataclass(frozen=True)
class PublicLearnAdmission:
    session_id: str = field(repr=False)
    scope: int
    generation: int
    query: str = field(repr=False)
    deadline: float
    review_id: str = field(default_factory=lambda: secrets.token_hex(16), init=False, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False, compare=False)
    _used: bool = field(default=False, init=False, repr=False, compare=False)

    def __post_init__(self):
        if not (
            _context(self.session_id)
            and _counter(self.scope)
            and _counter(self.generation)
            and _number(self.deadline)
            and self.deadline >= REVIEW_SECONDS
            and self.query == canonical_query(self.query)
        ):
            raise ProviderError("learn-public-review-required")

    @property
    def args(self):
        return {"query": self.query}

    def claim(self):
        with self._lock:
            if self._used:
                raise ProviderError("learn-public-review-consumed")
            object.__setattr__(self, "_used", True)


def admit(session_id, scope, generation, args, *, public_learn_reviewed, now):
    if public_learn_reviewed is not True or not _number(now):
        raise ProviderError("learn-public-review-required")
    return PublicLearnAdmission(
        session_id, scope, generation, **canonical_arguments(SEARCH, args), deadline=now + REVIEW_SECONDS
    )


class LearnRateGate:
    """One public search per minute, no automatic retries; refuse throttled access."""

    def __init__(self, *, monotonic=time.monotonic):
        self._clock, self._lock = monotonic, threading.Lock()
        self._next, self._inflight, self._blocked = 0.0, False, False

    def reserve(self):
        with self._lock:
            now = self._clock()
            if self._blocked or self._inflight or not _number(now) or now < self._next:
                raise ProviderError("learn-local-rate-limited")
            self._next, self._inflight = now + 60.0, True

    def release(self):
        with self._lock:
            self._inflight = False

    def blocked(self):
        with self._lock:
            self._blocked = True


def validated_sources(sources):
    if type(sources) is not list or not 1 <= len(sources) <= 8:
        raise ProviderError("learn-response-invalid")
    seen = set()
    for item in sources:
        if type(item) is not dict or set(item) != {"url", "title"}:
            raise ProviderError("learn-response-invalid")
        url, title = item["url"], item["title"]
        if not safe_source(url) or url in seen or any(ord(c) < 32 or 127 <= ord(c) <= 159 for c in url):
            raise ProviderError("learn-response-invalid")
        seen.add(url)
        if title is not None and (
            type(title) is not str
            or not title.strip()
            or len(title.encode("utf8")) > 480
            or any(ord(c) < 32 or 127 <= ord(c) <= 159 for c in title)
        ):
            raise ProviderError("learn-response-invalid")
    return sources


def isolated_env():
    # No inherited credentials, proxies, provider keys, Python code injection,
    # or SSL override. Only OS process requirements, same local venv interpreter.
    permitted = {"SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "COMSPEC", "TEMP", "TMP", "PATH", "PATHEXT"}
    return {key: value for key, value in os.environ.items() if key.upper() in permitted}


def _worker_command(root, target):
    return [
        sys.executable,
        "-I",
        "-B",
        str(Path(__file__).with_name("learn_public_mcp_worker.py")),
        str(root),
        str(target),
    ]


def _worker_search(root, query, current):
    """Fresh pinned SDK child, exact query through pipe; owner permit before search."""
    if not current():
        raise ProviderError("permission-revoked")
    child = None
    with tempfile.TemporaryDirectory(prefix="vance-public-learn-sdk-") as target:
        try:
            child = subprocess.Popen(
                _worker_command(root, target),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                env=isolated_env(),
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            responses = queue.Queue(maxsize=3)

            def read():
                try:
                    for _ in range(3):
                        line = child.stdout.readline(16385)
                        responses.put_nowait(line)
                        if not line or len(line) > 16384:
                            break
                except (OSError, ValueError, queue.Full):
                    pass

            reader = threading.Thread(target=read, name="vance-public-learn-pipe", daemon=True)
            reader.start()
            child.stdin.write(json.dumps({"query": query}, separators=(",", ":")).encode("utf8") + b"\n")
            child.stdin.flush()
            deadline = time.monotonic() + MAX_SECONDS

            def line():
                while current() and time.monotonic() < deadline:
                    try:
                        data = responses.get(timeout=0.08)
                        if len(data) > 16384:
                            break
                        return data
                    except queue.Empty:
                        pass
                raise ProviderError("permission-revoked" if not current() else "learn-response-unavailable")

            first = line()
            if first == b"READY\n":
                if not current():
                    raise ProviderError("permission-revoked")
                child.stdin.write(b"ALLOW\n")
                child.stdin.flush()
                raw = line()
                tail = line()
            else:
                raw, tail = b"", b""
            child.stdin.close()
            child.wait(timeout=max(0.1, min(2.0, deadline - time.monotonic())))
            if child.returncode == 2:
                raise ProviderError("learn-rate-limited")
            if child.returncode or tail or first != b"READY\n" or not current():
                raise ProviderError("permission-revoked" if not current() else "learn-response-unavailable")
            body = json.loads(raw.decode("utf8"))
            if type(body) is not dict or set(body) != {"sources"}:
                raise ProviderError("learn-response-invalid")
            return validated_sources(body["sources"])
        except ProviderError:
            raise
        except (OSError, ValueError, TypeError, UnicodeError, subprocess.SubprocessError, RecursionError):
            raise ProviderError("learn-response-unavailable") from None
        finally:
            if child is not None:
                if child.poll() is None:
                    child.kill()
                child.wait(timeout=5.0)
                for pipe in (child.stdin, child.stdout):
                    if pipe is not None:
                        pipe.close()


class LearnPublicConnector:
    def __init__(self, admission, sdk_root, gate, *, clock=time.time, monotonic=time.monotonic):
        if type(admission) is not PublicLearnAdmission or type(gate) is not LearnRateGate or sdk_root is None:
            raise ProviderError("learn-public-review-required")
        self._admission, self._root, self._gate = admission, Path(sdk_root), gate
        self._clock, self._mono, self._closed = clock, monotonic, threading.Event()

    def close(self):
        self._closed.set()

    def execute(self, operation, args, request_id, authorized):
        selected = canonical_arguments(operation, args)
        if selected != self._admission.args or not _context(request_id):
            raise ProviderError("learn-public-review-required")
        self._admission.claim()

        def current():
            return (
                not self._closed.is_set() and self._mono() < self._admission.deadline and authorized() is True
            )

        if not current():
            raise ProviderError("permission-revoked")
        self._gate.reserve()
        try:
            sources = validated_sources(_worker_search(self._root, selected["query"], current))
            if not current():
                raise ProviderError("permission-revoked")
            observed = self._clock()
            if not _number(observed) or not _number(observed + DISPLAY_SECONDS):
                raise ProviderError("learn-response-unavailable")
            return Evidence(
                PROVIDER,
                SEARCH,
                None,
                _iso(observed),
                {
                    "source": SOURCE,
                    "metadata_retention": RETENTION,
                    "untrusted_content": True,
                    "public_learn_reviewed": True,
                    "review_id": self._admission.review_id,
                    "scope": self._admission.scope,
                    "generation": self._admission.generation,
                    "query": selected["query"],
                    "sources": sources,
                    "display_until": _iso(observed + DISPLAY_SECONDS),
                    "answer_requested": False,
                },
            )
        except ProviderError as error:
            if error.code == "learn-rate-limited":
                self._gate.blocked()
            raise
        finally:
            self._gate.release()


def _validated_evidence(operation, args, evidence):
    selected = canonical_arguments(operation, args)
    if (
        type(evidence) is not Evidence
        or evidence.provider != PROVIDER
        or evidence.operation != SEARCH
        or evidence.external_id is not None
        or evidence.verified is not True
    ):
        raise ValueError()
    data = evidence.data
    if (
        type(data) is not dict
        or set(data)
        != {
            "source",
            "metadata_retention",
            "untrusted_content",
            "public_learn_reviewed",
            "review_id",
            "scope",
            "generation",
            "query",
            "sources",
            "display_until",
            "answer_requested",
        }
        or data["source"] != SOURCE
        or data["metadata_retention"] != RETENTION
        or data["untrusted_content"] is not True
        or data["public_learn_reviewed"] is not True
        or data["answer_requested"] is not False
        or data["query"] != selected["query"]
        or not _context(data["review_id"])
        or not _counter(data["scope"])
        or not _counter(data["generation"])
    ):
        raise ValueError()
    if not 0 < _time(data["display_until"]) - _time(evidence.retrieved_at) <= DISPLAY_SECONDS + 0.000001:
        raise ValueError()
    validated_sources(data["sources"])
    return evidence


_ERRORS = (
    ProviderError,
    ValueError,
    KeyError,
    TypeError,
    AttributeError,
    OverflowError,
    OSError,
    UnicodeError,
)


def transient_display(operation, args, evidence, *, now=None):
    try:
        checked = _validated_evidence(operation, args, evidence)
        now = time.time() if now is None else now
        if not _number(now) or not _time(checked.retrieved_at) <= now < _time(checked.data["display_until"]):
            return None
        return json.loads(
            json.dumps(
                {
                    **{
                        key: checked.data[key]
                        for key in (
                            "source",
                            "metadata_retention",
                            "query",
                            "sources",
                            "display_until",
                            "answer_requested",
                        )
                    },
                    "retrieved_at": checked.retrieved_at,
                }
            )
        )
    except _ERRORS:
        return None


def durable_audit_receipt(operation, args, evidence):
    try:
        checked = _validated_evidence(operation, args, evidence)
        return {
            "provider": PROVIDER,
            "operation": SEARCH,
            "verified": True,
            "retrieved_at": checked.retrieved_at,
            "provider_metadata_persisted": False,
        }
    except _ERRORS:
        return None
