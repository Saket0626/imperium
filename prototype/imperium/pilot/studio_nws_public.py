"""Explicit one-use owner Studio public forecast review, with transient display.

No conversational model, account grant, queued task or durable coordinates.
The host owns admission/current-session checks and generic audit publication.
"""

from dataclasses import dataclass, field
from datetime import datetime
import re
import secrets
import threading
import time

from .contracts import ProviderError
from . import nws_public_plan as plan, nws_public_provider as nws


PREVIEW = "nws-public-forecast-preview"
CONFIRM = "nws-public-forecast-confirm"
RESULT = "nws-public-forecast-result"
RETIRE = "nws-public-forecast-retire"
CONTROL_TYPES = frozenset({PREVIEW, CONFIRM, RETIRE})
REVIEW_SECONDS = 120.0
_REQUEST = re.compile(r"[a-f0-9]{24}\Z", re.ASCII)
_REVIEW = re.compile(r"[a-f0-9]{32}\Z", re.ASCII)


def _nonce(value, pattern):
    return type(value) is str and bool(pattern.fullmatch(value))


def _binding(frame):
    scope, generation = frame.get("scope"), frame.get("generation")
    return type(scope) is int and scope >= 0 and type(generation) is int and generation >= 0


@dataclass
class Review:
    preview_request: str
    review_id: str
    scope: int
    generation: int
    args: dict = field(repr=False)
    expires: float
    confirm_request: str | None = None
    connector: nws.NwsForecastConnector | None = None


class PublicForecastPanel:
    """Bound to one local session. Caller admits only an idle normal owner.

    `current` has no network and checks the host's present authorization.
    `publish` must recheck authorization under the host work lock, commit
    the generic audit (if verified), then send the exact bound frame.
    """

    def __init__(
        self, session_id, user_agent, gate, current, publish, *, clock=time.time, monotonic=time.monotonic
    ):
        self._session_id, self._ua, self._gate = session_id, nws.validate_user_agent(user_agent), gate
        self._current, self._publish = current, publish
        self._clock, self._monotonic = clock, monotonic
        self._lock = threading.RLock()
        self._review: Review | None = None
        self._worker: threading.Thread | None = None
        self._closed = False

    def _allowed(self, review: Review):
        with self._lock:
            active = not self._closed and self._review is review and self._monotonic() < review.expires
        return active and self._current(review.scope, review.generation) is True

    def current(self, review):
        """Host rechecks under its own work lock; no panel lock held by I/O."""
        return self._allowed(review)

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
            self._review = None
            if review is not None and review.connector is not None:
                review.connector.close()

    def _result(self, review, *, status="unavailable", view=None, display_ms=0):
        return {
            "type": RESULT,
            "request": review.confirm_request,
            "scope": review.scope,
            "generation": review.generation,
            "review_id": review.review_id,
            "status": status,
            "view": view,
            "display_ms": display_ms,
        }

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
            if self._closed or (self._worker is not None and self._worker.is_alive()):
                return result
            self.retire()
            try:
                args = nws.canonical_arguments(nws.FORECAST_GET, frame["args"])
            except ProviderError:
                return result
            if self._current(frame["scope"], frame["generation"]) is not True:
                return result
            review = Review(
                frame["request"],
                secrets.token_hex(16),
                frame["scope"],
                frame["generation"],
                args,
                self._monotonic() + REVIEW_SECONDS,
            )
            self._review = review
            result["review"] = {"review_id": review.review_id, "args": dict(args), "expires_in_ms": 120000}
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
                "args",
                "public_location_reviewed",
            }
            or frame.get("type") != CONFIRM
            or not _binding(frame)
            or not _nonce(frame.get("request"), _REQUEST)
            or not _nonce(frame.get("preview_request"), _REQUEST)
            or not _nonce(frame.get("review_id"), _REVIEW)
            or frame["request"] == frame["preview_request"]
            or frame["public_location_reviewed"] is not True
        ):
            return None
        with self._lock:
            review = self._review
            # Answer a valid-shaped refused confirmation generically. Never
            # disclose whether another nonce is currently open.
            refused = Review(
                frame["preview_request"],
                frame["review_id"],
                frame["scope"],
                frame["generation"],
                {},
                0,
                frame["request"],
            )
            if review is None or (
                review.preview_request,
                review.review_id,
                review.scope,
                review.generation,
            ) != (frame["preview_request"], frame["review_id"], frame["scope"], frame["generation"]):
                return self._result(refused)
            if review.confirm_request is not None or self._closed or not self._allowed(review):
                return self._result(refused)
            try:
                confirmed = nws.canonical_arguments(nws.FORECAST_GET, frame["args"])
            except ProviderError:
                confirmed = None
            if confirmed is None or confirmed != review.args or frame["args"] != confirmed:
                self.retire()
                return self._result(refused)
            try:
                admission = nws.admit(
                    self._session_id,
                    review.scope,
                    review.generation,
                    review.args,
                    public_location_reviewed=True,
                    now=self._monotonic(),
                )
                connector = nws.NwsForecastConnector(
                    admission,
                    self._ua,
                    self._gate,
                    clock=self._clock,
                    monotonic=self._monotonic,
                )
            except ProviderError:
                self.retire()
                return self._result(refused)
            review.confirm_request, review.connector = frame["request"], connector
            worker = threading.Thread(
                target=self._execute, args=(review, admission, connector), name="vance-public-forecast"
            )
            self._worker = worker
            worker.start()
        return None

    def _execute(self, review, admission, connector):
        audit, view, display_ms = None, None, 0
        status = "unavailable"
        try:
            evidence = connector.execute(
                nws.FORECAST_GET, review.args, secrets.token_hex(16), lambda: self._allowed(review)
            )
            if self._allowed(review) and plan.receipt_matches(admission, review.args, evidence):
                now = self._clock()
                view = nws.transient_display(nws.FORECAST_GET, review.args, evidence, now=now)
                audit = nws.durable_audit_receipt(nws.FORECAST_GET, review.args, evidence)
                if view is not None and audit is not None:
                    fresh = datetime.fromisoformat(view["fresh_until"].replace("Z", "+00:00")).timestamp()
                    display_ms = min(60000, int((fresh - now) * 1000))
                    if 0 < display_ms <= 60000:
                        status = "verified"
        except ProviderError as error:
            if error.code in {"nws-rate-limited", "nws-local-rate-limited"}:
                status = "throttled"
            elif error.code == "permission-revoked":
                status = "cancelled"
        except (ValueError, TypeError, OverflowError, KeyError, AttributeError, OSError):
            pass
        finally:
            connector.close()
        if status != "verified":
            audit, view, display_ms = None, None, 0
        try:
            if self._allowed(review):
                # No raw provider metadata is retained on this object. The host
                # rechecks current binding and may publish only the generic audit.
                self._publish(
                    self, review, self._result(review, status=status, view=view, display_ms=display_ms), audit
                )
        finally:
            with self._lock:
                if self._review is review:
                    self._review = None

    def close(self, *, timeout=30):
        with self._lock:
            self._closed = True
            self.retire()
            worker = self._worker
        if worker is not None:
            worker.join(timeout)
            return not worker.is_alive()
        return True
