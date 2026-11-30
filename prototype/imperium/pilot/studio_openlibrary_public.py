"""Explicit local normal-owner public ISBN review and temporary result lane."""

from dataclasses import dataclass, field
from datetime import datetime
from hashlib import sha256
import hmac
import math
import re
import secrets
import threading
import time

from .contracts import ProviderError
from .store import encode
from . import openlibrary_public_plan as plan, openlibrary_public_provider as openlibrary


PREVIEW = "openlibrary-public-isbn-preview"
CONFIRM = "openlibrary-public-isbn-confirm"
RESULT = "openlibrary-public-isbn-result"
RETIRE = "openlibrary-public-isbn-retire"
CONTROL_TYPES = frozenset({PREVIEW, CONFIRM, RETIRE})
VERSION = "studio-public-isbn-v1"
REVIEW_SECONDS = 120.0
PROCESS_RATE_GATE = openlibrary.OpenLibraryRateGate()
_REQUEST = re.compile(r"[a-f0-9]{24}\Z", re.ASCII)
_REVIEW = re.compile(r"[a-f0-9]{32}\Z", re.ASCII)
_DIGEST = re.compile(r"[a-f0-9]{64}\Z", re.ASCII)


def _nonce(value, pattern):
    return type(value) is str and pattern.fullmatch(value) is not None


def _binding(frame):
    return all(
        type(frame.get(key)) is int and 0 <= frame[key] <= 2**53 - 1 for key in ("scope", "generation")
    )


def _time(value):
    return type(value) in (float, int) and math.isfinite(value) and 0 <= value <= 253402300799


@dataclass
class Review:
    preview_request: str
    review_id: str
    review_digest: str
    scope: int
    generation: int
    args: dict = field(repr=False)
    created: float
    expires: float
    confirm_request: str | None = None
    connector: openlibrary.OpenLibraryIsbnConnector | None = field(default=None, repr=False)


class PublicIsbnPanel:
    """One ephemeral owner session; caller owns all current-context checks.

    No provider credentials, model, work task, durable ISBN or raw output.
    `publish` must recheck the exact review under host work lock and persist
    only the generic audit before sending any temporary verified projection.
    """

    def __init__(
        self, session_id, user_agent, gate, current, publish, *, clock=time.time, monotonic=time.monotonic
    ):
        if (
            not _nonce(session_id, _REVIEW)
            or type(gate) is not openlibrary.OpenLibraryRateGate
            or not callable(current)
            or not callable(publish)
        ):
            raise ProviderError("openlibrary-public-isbn-review-required")
        self._session_id, self._ua, self._gate = session_id, openlibrary.validate_user_agent(user_agent), gate
        self._current, self._publish = current, publish
        self._clock, self._mono = clock, monotonic
        self._lock = threading.RLock()
        self._review: Review | None = None
        self._worker: threading.Thread | None = None
        self._closed = False

    def _live_locked(self, review: Review):
        now = self._mono()
        return (
            not self._closed
            and self._review is review
            and _time(now)
            and review.created <= now < review.expires
        )

    def _allowed(self, review):
        with self._lock:
            if not self._live_locked(review):
                return False
        try:
            allowed = self._current(review.scope, review.generation) is True
        except Exception:
            allowed = False
        with self._lock:
            return allowed and self._live_locked(review)

    def current(self, review):
        return self._allowed(review)

    def _retire_locked(self):
        review, self._review = self._review, None
        if review is not None and review.connector is not None:
            review.connector.close()

    def retire(self, frame=None):
        with self._lock:
            review = self._review
            if frame is not None and (
                type(frame) is not dict
                or set(frame) != {"type", "scope", "generation", "preview_request"}
                or frame.get("type") != RETIRE
                or not _binding(frame)
                or not _nonce(frame.get("preview_request"), _REQUEST)
                or review is None
                or (review.scope, review.generation, review.preview_request)
                != (frame["scope"], frame["generation"], frame["preview_request"])
            ):
                return
            self._retire_locked()

    def _result(self, review, *, status="unavailable", view=None, display_ms=0):
        return {
            "type": RESULT,
            "request": review.confirm_request,
            "scope": review.scope,
            "generation": review.generation,
            "review_id": review.review_id,
            "review_digest": review.review_digest,
            "status": status,
            "view": view,
            "display_ms": display_ms,
        }

    def _digest(self, preview_request, review_id, scope, generation, args):
        return sha256(
            encode([VERSION, self._session_id, preview_request, review_id, scope, generation, args]).encode()
        ).hexdigest()

    def preview(self, frame):
        if (
            type(frame) is not dict
            or set(frame) != {"type", "request", "scope", "generation", "args"}
            or frame.get("type") != PREVIEW
            or not _binding(frame)
            or not _nonce(frame.get("request"), _REQUEST)
        ):
            return None
        result = {key: frame[key] for key in ("type", "request", "scope", "generation")}
        result["review"] = None
        with self._lock:
            if self._closed or self._worker is not None and self._worker.is_alive():
                return result
            self._retire_locked()
            try:
                args = openlibrary.canonical_arguments(openlibrary.ISBN_GET, frame["args"])
            except ProviderError:
                return result
            now = self._mono()
            if not _time(now) or not _time(now + REVIEW_SECONDS):
                return result
            review_id = secrets.token_hex(16)
            review = Review(
                frame["request"],
                review_id,
                self._digest(frame["request"], review_id, frame["scope"], frame["generation"], args),
                frame["scope"],
                frame["generation"],
                args,
                now,
                now + REVIEW_SECONDS,
            )
            self._review = review
        if self._allowed(review):
            with self._lock:
                if self._live_locked(review):
                    result["review"] = {
                        "review_id": review.review_id,
                        "review_digest": review.review_digest,
                        "args": dict(review.args),
                        "expires_in_ms": 120000,
                    }
                    return result
        with self._lock:
            if self._review is review:
                self._retire_locked()
        return result

    def confirm(self, frame):
        if (
            type(frame) is not dict
            or set(frame)
            != {
                "type",
                "request",
                "scope",
                "generation",
                "preview_request",
                "review_id",
                "review_digest",
                "args",
                "public_isbn_reviewed",
            }
            or frame.get("type") != CONFIRM
            or not _binding(frame)
            or not _nonce(frame.get("request"), _REQUEST)
            or not _nonce(frame.get("preview_request"), _REQUEST)
            or frame["request"] == frame["preview_request"]
            or not _nonce(frame.get("review_id"), _REVIEW)
            or not _nonce(frame.get("review_digest"), _DIGEST)
            or frame["public_isbn_reviewed"] is not True
        ):
            return None
        refused = Review(
            frame["preview_request"],
            frame["review_id"],
            frame["review_digest"],
            frame["scope"],
            frame["generation"],
            {},
            0,
            0,
            frame["request"],
        )
        with self._lock:
            review = self._review
            if review is None or (
                review.preview_request,
                review.review_id,
                review.scope,
                review.generation,
            ) != (frame["preview_request"], frame["review_id"], frame["scope"], frame["generation"]):
                return self._result(refused)
            if review.confirm_request is not None or not self._live_locked(review):
                return self._result(refused)
            try:
                args = openlibrary.canonical_arguments(openlibrary.ISBN_GET, frame["args"])
            except ProviderError:
                args = None
            if (
                args is None
                or args != review.args
                or frame["args"] != args
                or not hmac.compare_digest(frame["review_digest"], review.review_digest)
                or not hmac.compare_digest(
                    review.review_digest,
                    self._digest(
                        review.preview_request, review.review_id, review.scope, review.generation, review.args
                    ),
                )
            ):
                self._retire_locked()
                return self._result(refused)
        if not self._allowed(review):
            return self._result(refused)
        with self._lock:
            if not self._live_locked(review) or review.confirm_request is not None:
                return self._result(refused)
            try:
                admission = openlibrary.admit(
                    self._session_id,
                    review.scope,
                    review.generation,
                    review.args,
                    public_isbn_reviewed=True,
                    now=self._mono(),
                )
                connector = openlibrary.OpenLibraryIsbnConnector(
                    admission, self._ua, self._gate, clock=self._clock, monotonic=self._mono
                )
            except ProviderError:
                self._retire_locked()
                return self._result(refused)
            review.confirm_request, review.connector = frame["request"], connector
            worker = threading.Thread(
                target=self._execute, args=(review, admission, connector), name="vance-public-isbn"
            )
            self._worker = worker
            try:
                worker.start()
            except RuntimeError:
                self._worker = None
                self._retire_locked()
                return self._result(refused)
        return None

    def _execute(self, review, admission, connector):
        audit, view, display_ms = None, None, 0
        status = "unavailable"
        try:
            evidence = connector.execute(
                openlibrary.ISBN_GET, review.args, secrets.token_hex(16), lambda: self._allowed(review)
            )
            if self._allowed(review) and plan.receipt_matches(admission, review.args, evidence):
                now = self._clock()
                view = openlibrary.transient_display(openlibrary.ISBN_GET, review.args, evidence, now=now)
                audit = openlibrary.durable_audit_receipt(openlibrary.ISBN_GET, review.args, evidence)
                if view is not None and audit is not None:
                    expiry = datetime.fromisoformat(view["display_until"]).timestamp()
                    display_ms = min(60000, int((expiry - now) * 1000))
                    if display_ms > 0:
                        status = "verified"
        except ProviderError as error:
            if error.code in {"openlibrary-rate-limited", "openlibrary-local-rate-limited"}:
                status = "throttled"
            elif error.code == "openlibrary-record-not-found":
                status = "not-found"
            elif error.code == "permission-revoked":
                status = "cancelled"
        except Exception:
            pass  # Never expose provider/request/model data in diagnostics.
        finally:
            connector.close()
        if status != "verified":
            audit, view, display_ms = None, None, 0
        try:
            if self._allowed(review):
                self._publish(
                    self, review, self._result(review, status=status, view=view, display_ms=display_ms), audit
                )
        except Exception:
            pass
        finally:
            with self._lock:
                if self._review is review:
                    self._retire_locked()

    def close(self, *, timeout=30):
        with self._lock:
            self._closed = True
            self._retire_locked()
            worker = self._worker
        if worker is not None:
            worker.join(timeout)
            return not worker.is_alive()
        return True
