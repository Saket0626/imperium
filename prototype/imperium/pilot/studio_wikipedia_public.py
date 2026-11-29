"""Session-bound one-use public Wikipedia article review and temporary result."""

from dataclasses import dataclass, field
from datetime import datetime
from hashlib import sha256
import hmac
import secrets
import threading
import time

from .contracts import ProviderError
from .store import encode
from .studio_crossref_public import _nonce, _binding, _time, _REQUEST, _REVIEW, _DIGEST
from . import wikipedia_public_plan as plan, wikipedia_public_provider as wiki


PREVIEW = "wikipedia-public-article-preview"
CONFIRM = "wikipedia-public-article-confirm"
RESULT = "wikipedia-public-article-result"
RETIRE = "wikipedia-public-article-retire"
CONTROL_TYPES = frozenset({PREVIEW, CONFIRM, RETIRE})
VERSION = "studio-public-wikipedia-v1"
REVIEW_SECONDS = wiki.REVIEW_SECONDS
PROCESS_RATE_GATE = wiki.WikipediaRateGate()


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
    connector: wiki.WikipediaArticleConnector | None = field(default=None, repr=False)


class PublicArticlePanel:
    """No durable title, intro, task or model; host owns auth/publication fence.

    ``publish`` must atomically recheck current scope and panel.current(review)
    against all host retire/Stop/hidden/End/other input before persisting generic
    audit and sending a transient view. No result is cached for replay.
    """

    def __init__(
        self, session_id, user_agent, gate, current, publish, *, clock=time.time, monotonic=time.monotonic
    ):
        if (
            not _nonce(session_id, _REVIEW)
            or type(gate) is not wiki.WikipediaRateGate
            or not callable(current)
            or not callable(publish)
        ):
            raise ProviderError("wikipedia-public-title-review-required")
        self._session_id, self._ua, self._gate = session_id, wiki.validate_user_agent(user_agent), gate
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

    def current(self, review: Review):
        with self._lock:
            if not self._live_locked(review):
                return False
        try:
            allowed = self._current(review.scope, review.generation) is True
        except Exception:
            allowed = False
        with self._lock:
            return allowed and self._live_locked(review)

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
                or frame["type"] != RETIRE
                or not _binding(frame)
                or not _nonce(frame["preview_request"], _REQUEST)
                or review is None
                or (review.scope, review.generation, review.preview_request)
                != (frame["scope"], frame["generation"], frame["preview_request"])
            ):
                return
            self._retire_locked()

    def poll(self):
        """True while a live unconsumed or in-flight review is current; retire stale.

        A completed ephemeral result lives only in the host/browser publication;
        polling it can never expose or recover old content.
        """
        with self._lock:
            review = self._review
        if review is None:
            return False
        if self.current(review):
            return True
        with self._lock:
            if self._review is review:
                self._retire_locked()
        return False

    def _digest(self, review):
        return sha256(
            encode(
                [
                    VERSION,
                    self._session_id,
                    review.preview_request,
                    review.review_id,
                    review.scope,
                    review.generation,
                    review.args,
                ]
            ).encode()
        ).hexdigest()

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

    def preview(self, frame):
        if (
            type(frame) is not dict
            or set(frame) != {"type", "request", "scope", "generation", "args"}
            or frame["type"] != PREVIEW
            or not _binding(frame)
            or not _nonce(frame["request"], _REQUEST)
        ):
            return None
        result = {key: frame[key] for key in ("type", "request", "scope", "generation")}
        result["review"] = None
        with self._lock:
            if self._closed or self._worker is not None and self._worker.is_alive():
                return result
            self._retire_locked()
            try:
                args = wiki.canonical_arguments(wiki.ARTICLE_GET, frame["args"])
            except ProviderError:
                return result
            now = self._mono()
            if not _time(now) or not _time(now + REVIEW_SECONDS):
                return result
            review = Review(
                frame["request"],
                secrets.token_hex(16),
                "",
                frame["scope"],
                frame["generation"],
                args,
                now,
                now + REVIEW_SECONDS,
            )
            review.review_digest = self._digest(review)
            self._review = review
        if self.current(review):
            with self._lock:
                now = self._mono()
                if self._live_locked(review) and _time(now) and review.created <= now < review.expires:
                    expiry_ms = int((review.expires - now) * 1000)
                    if 0 < expiry_ms <= 120000:
                        result["review"] = {
                            "review_id": review.review_id,
                            "review_digest": review.review_digest,
                            "args": dict(review.args),
                            "expires_in_ms": expiry_ms,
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
                "public_title_reviewed",
            }
            or frame["type"] != CONFIRM
            or not _binding(frame)
            or not _nonce(frame["request"], _REQUEST)
            or not _nonce(frame["preview_request"], _REQUEST)
            or frame["request"] == frame["preview_request"]
            or not _nonce(frame["review_id"], _REVIEW)
            or not _nonce(frame["review_digest"], _DIGEST)
            or frame["public_title_reviewed"] is not True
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
            ) != (refused.preview_request, refused.review_id, refused.scope, refused.generation):
                return self._result(refused)
            if review.confirm_request is not None or not self._live_locked(review):
                return self._result(refused)
            try:
                args = wiki.canonical_arguments(wiki.ARTICLE_GET, frame["args"])
            except ProviderError:
                args = None
            if (
                args is None
                or args != review.args
                or frame["args"] != args
                or not hmac.compare_digest(frame["review_digest"], review.review_digest)
                or not hmac.compare_digest(review.review_digest, self._digest(review))
            ):
                self._retire_locked()
                return self._result(refused)
        if not self.current(review):
            return self._result(refused)
        with self._lock:
            if not self._live_locked(review) or review.confirm_request is not None:
                return self._result(refused)
            try:
                admission = wiki.admit(
                    self._session_id,
                    review.scope,
                    review.generation,
                    review.args,
                    public_title_reviewed=True,
                    now=self._mono(),
                )
                connector = wiki.WikipediaArticleConnector(
                    admission, self._ua, self._gate, clock=self._clock, monotonic=self._mono
                )
                review.confirm_request, review.connector = frame["request"], connector
                worker = threading.Thread(
                    target=self._execute, args=(review, admission, connector), name="vance-public-wikipedia"
                )
                self._worker = worker
                worker.start()
            except (ProviderError, RuntimeError):
                self._worker = None
                self._retire_locked()
                return self._result(refused)
        return None

    def _execute(self, review, admission, connector):
        audit, view, display_ms, status = None, None, 0, "unavailable"
        try:
            evidence = connector.execute(
                wiki.ARTICLE_GET, review.args, secrets.token_hex(16), lambda: self.current(review)
            )
            if self.current(review) and plan.receipt_matches(admission, review.args, evidence):
                now = self._clock()
                view = wiki.transient_display(wiki.ARTICLE_GET, review.args, evidence, now=now)
                audit = wiki.durable_audit_receipt(wiki.ARTICLE_GET, review.args, evidence)
                if view is not None and audit is not None:
                    expiry = datetime.fromisoformat(view["display_until"]).timestamp()
                    display_ms = min(60000, int((expiry - now) * 1000))
                    if display_ms > 0:
                        status = "verified"
        except ProviderError as error:
            status = {
                "wikipedia-rate-limited": "throttled",
                "wikipedia-local-rate-limited": "throttled",
                "wikipedia-article-not-found": "not-found",
                "wikipedia-redirect-not-followed": "redirect",
                "wikipedia-disambiguation-not-expanded": "disambiguation",
                "permission-revoked": "cancelled",
            }.get(error.code, "unavailable")
        except Exception:
            pass  # no title, query, provider text or diagnostic body in logs
        finally:
            connector.close()
        if status != "verified":
            audit, view, display_ms = None, None, 0
        try:
            if self.current(review):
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
