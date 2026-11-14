"""Scoped lead priority changes for an explicitly configured business adapter."""
from dataclasses import dataclass
from contextlib import closing
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import stat
from threading import Lock
from typing import Callable


_ID = re.compile(r"[A-Za-z0-9_.:-]{1,128}")
_PRIORITIES = frozenset(("normal", "high", "urgent"))


@dataclass(frozen=True)
class PriorityChange:
    business: str
    role: str
    destination: str
    lead: str
    version: str
    priority: str


@dataclass(frozen=True)
class PriorityGrant:
    business: str
    role: str
    destination: str
    revision: str
    expires_at: datetime
    automatic_priorities: frozenset
    allow_review: bool = False


@dataclass(frozen=True)
class PriorityReview:
    ticket: str
    change: PriorityChange
    reason: str


@dataclass(frozen=True)
class PrioritySourceEvent:
    source: str
    change: PriorityChange


@dataclass(frozen=True)
class PrioritySource:
    business: str
    identifier: str
    verify: Callable[[object], object]
    current: Callable[[PrioritySourceEvent], bool]

    def __post_init__(self):
        if (not all(type(value) is str and _ID.fullmatch(value) for value in (self.business, self.identifier))
                or not callable(self.verify) or not callable(self.current)):
            raise ValueError("invalid lead priority source")


class LeadDecisions:
    """Apply only exact priority updates; the adapter checks its fence before writing."""

    def __init__(self, database, *, authorized, apply, clock, source=None):
        if source is not None and type(source) is not PrioritySource:
            raise ValueError("invalid lead priority source")
        self._authorized, self._apply, self._clock = authorized, apply, clock
        self._source = source
        self._database = Path(database)
        parent = self._database.parent
        info = parent.stat()
        if (not self._database.is_absolute() or parent.resolve(strict=True) != parent
                or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700):
            raise ValueError("decision journal must be private")
        fd = os.open(self._database, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        try:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                    or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1):
                raise ValueError("decision journal must be private")
        finally:
            os.close(fd)
        self._lock = Lock()
        self._pending = None
        with closing(sqlite3.connect(self._database)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS priority_decisions (
                target TEXT PRIMARY KEY, priority TEXT NOT NULL, outcome TEXT NOT NULL
            )""")

    def _grant(self, change):
        try:
            grant = self._authorized(change.business, change.role, change.destination)
            now = self._clock()
            if (type(grant) is PriorityGrant and
                    (grant.business, grant.role, grant.destination) ==
                    (change.business, change.role, change.destination)
                    and type(grant.revision) is str and _ID.fullmatch(grant.revision)
                    and type(grant.automatic_priorities) is frozenset
                    and grant.automatic_priorities <= _PRIORITIES
                    and type(grant.allow_review) is bool
                    and type(grant.expires_at) is datetime and grant.expires_at.utcoffset() is not None
                    and now.utcoffset() is not None and now < grant.expires_at):
                return grant
        except Exception:
            pass
        return None

    def propose(self, change):
        if self._source is not None:
            return "refused"
        return self._propose(change, lambda: True)

    def receive(self, ingress):
        source = self._source
        if source is None:
            return "refused"
        try:
            event = source.verify(ingress)
        except Exception:
            return "refused"
        if (type(event) is not PrioritySourceEvent or type(event.source) is not str
                or event.source != source.identifier or type(event.change) is not PriorityChange
                or type(event.change.business) is not str or event.change.business != source.business):
            return "refused"

        def current():
            try:
                return source.current(event) is True
            except Exception:
                return False

        return self._propose(event.change, current)

    def _propose(self, change, source_current):
        if (type(change) is not PriorityChange or type(change.priority) is not str or change.priority not in _PRIORITIES
                or not all(type(value) is str and _ID.fullmatch(value) for value in (
                    change.business, change.role, change.destination, change.lead, change.version))):
            return "refused"
        grant = self._grant(change)
        if grant is None or not source_current() or self._grant(change) != grant:
            return "refused"
        if change.priority in grant.automatic_priorities:
            return self._execute(change, grant, source_current)
        if not grant.allow_review:
            return "refused"
        review = PriorityReview(secrets.token_hex(16), change, "This priority is outside the automatic grant.")
        with self._lock:
            self._pending = review, grant, source_current
        return review

    def confirm(self, review, *, human_confirmed):
        with self._lock:
            pending = self._pending
            if (pending is None or type(review) is not PriorityReview
                    or type(review.ticket) is not str or review.ticket != pending[0].ticket):
                return "refused"
            self._pending = None
        if human_confirmed is not True or review != pending[0]:
            return "refused"
        return self._execute(pending[0].change, pending[1], pending[2])

    def pending_review(self):
        with self._lock:
            pending = self._pending
        if pending is None or not self._is_current(pending[0].change, pending[1], pending[2]):
            return None
        with self._lock:
            return pending[0] if self._pending is pending else None

    def _is_current(self, change, grant, source_current):
        # A provider freshness check can run while the local grant is changing.
        return self._grant(change) == grant and source_current() and self._grant(change) == grant

    def _execute(self, change, grant, source_current):
        def current():
            return self._is_current(change, grant, source_current)

        if not current():
            return "not-dispatched"
        key = hashlib.sha256(json.dumps((change.business, change.destination, change.lead, change.version))
                             .encode("ascii")).hexdigest()
        try:
            with closing(sqlite3.connect(self._database)) as db, db:
                inserted = db.execute("INSERT OR IGNORE INTO priority_decisions VALUES (?, ?, 'outcome-unknown')",
                                      (key, change.priority)).rowcount
                if not inserted:
                    prior = db.execute("SELECT priority, outcome FROM priority_decisions WHERE target = ?",
                                       (key,)).fetchone()
                    return "duplicate-" + prior[1] if prior[0] == change.priority else "decision-conflict"
        except sqlite3.Error:
            return "receipt-unavailable"
        outcome = "not-dispatched"
        if current():
            try:
                result = self._apply(change, key, current)
                outcome = result if type(result) is str and result in {
                    "applied", "stale-record", "not-dispatched",
                } else "outcome-unknown"
            except Exception:
                outcome = "outcome-unknown"
        try:
            with closing(sqlite3.connect(self._database)) as db, db:
                db.execute("UPDATE priority_decisions SET outcome = ? WHERE target = ?", (outcome, key))
        except sqlite3.Error:
            return "outcome-unknown"
        return outcome
