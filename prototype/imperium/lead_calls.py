"""Local admission and dispatch for calls to a configured business owner."""
from contextlib import closing
from dataclasses import dataclass
from datetime import timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
from zoneinfo import ZoneInfo


_ID = re.compile(r"[A-Za-z0-9_.:-]{1,128}")
_KINDS = {"inquiry": "A new inquiry is ready for review.",
          "qualified": "A qualified lead is ready for review."}
_OUTCOMES = {"accepted", "refused", "no-answer", "not-dispatched", "outcome-unknown"}


@dataclass(frozen=True)
class LeadEvent:
    business: str
    source: str
    identifier: str
    kind: str


@dataclass(frozen=True)
class LeadCallGrant:
    business: str
    source: str
    owner: str
    destination: str
    revision: str
    zone: str
    start_hour: int
    end_hour: int
    cooldown_seconds: int

    def __post_init__(self):
        if (not all(type(value) is str and _ID.fullmatch(value) for value in (
                self.business, self.source, self.owner, self.destination, self.revision))
                or not all(type(value) is int for value in (self.start_hour, self.end_hour, self.cooldown_seconds))
                or not 0 <= self.start_hour < self.end_hour <= 24
                or not 0 <= self.cooldown_seconds <= 86400):
            raise ValueError("invalid lead-call grant")
        ZoneInfo(self.zone)


class LeadCalls:
    """The verifier authenticates ingress; dispatch calls the supplied fence before dialing."""

    def __init__(self, database, *, verify, authorized, dispatch, clock):
        self._verify, self._authorized, self._dispatch, self._clock = verify, authorized, dispatch, clock
        self._database = Path(database)
        parent = self._database.parent
        info = parent.stat()
        if (not self._database.is_absolute() or parent.resolve(strict=True) != parent
                or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700):
            raise ValueError("lead-call journal must be private")
        fd = os.open(self._database, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        try:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                    or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1):
                raise ValueError("lead-call journal must be private")
        finally:
            os.close(fd)
        with closing(sqlite3.connect(self._database)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS lead_calls (
                event TEXT PRIMARY KEY, kind TEXT NOT NULL, owner_scope TEXT NOT NULL,
                started REAL NOT NULL, outcome TEXT NOT NULL
            )""")
            db.execute("CREATE INDEX IF NOT EXISTS lead_calls_owner ON lead_calls(owner_scope, started)")

    @staticmethod
    def _digest(*values):
        return hashlib.sha256(json.dumps(values).encode("ascii")).hexdigest()

    def _reserve(self, event, grant, key, now):
        owner_scope = self._digest(grant.business, grant.owner)
        with closing(sqlite3.connect(self._database)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            prior = db.execute("SELECT kind, outcome FROM lead_calls WHERE event = ?", (key,)).fetchone()
            if prior:
                return "duplicate-" + prior[1] if event.kind == prior[0] else "event-conflict"
            if not grant.start_hour <= now.astimezone(ZoneInfo(grant.zone)).hour < grant.end_hour:
                return "outside-call-hours"
            timestamp = now.timestamp()
            recent = db.execute("SELECT 1 FROM lead_calls WHERE owner_scope = ? AND started > ? "
                                "AND outcome != 'not-dispatched' LIMIT 1",
                                (owner_scope, timestamp - grant.cooldown_seconds)).fetchone()
            if recent:
                return "cooldown"
            db.execute("INSERT INTO lead_calls VALUES (?, ?, ?, ?, 'outcome-unknown')",
                       (key, event.kind, owner_scope, timestamp))
        return None

    def receive(self, ingress):
        try:
            event = self._verify(ingress)
            if (type(event) is not LeadEvent or type(event.kind) is not str or event.kind not in _KINDS
                    or not all(type(value) is str and _ID.fullmatch(value)
                               for value in (event.business, event.source, event.identifier))):
                return "refused"
            grant = self._authorized(event.business, event.source)
            if type(grant) is not LeadCallGrant or (grant.business, grant.source) != (event.business, event.source):
                return "refused"
            now = self._clock()
            if now.utcoffset() is None:
                return "refused"
            now = now.astimezone(timezone.utc)
        except Exception:
            return "refused"
        key = self._digest(event.business, event.source, event.identifier)
        try:
            prior = self._reserve(event, grant, key, now)
        except sqlite3.Error:
            return "receipt-unavailable"
        if prior:
            return prior
        def current():
            try:
                latest = self._authorized(event.business, event.source)
                dispatch_time = self._clock()
                return (type(latest) is LeadCallGrant and latest == grant and dispatch_time.utcoffset() is not None
                        and grant.start_hour <= dispatch_time.astimezone(ZoneInfo(grant.zone)).hour < grant.end_hour)
            except Exception:
                return False

        outcome = "not-dispatched"
        if current():
            try:
                result = self._dispatch(grant, key, _KINDS[event.kind], current)
                outcome = result if type(result) is str and result in _OUTCOMES else "outcome-unknown"
            except Exception:
                outcome = "outcome-unknown"
        try:
            with closing(sqlite3.connect(self._database)) as db, db:
                db.execute("UPDATE lead_calls SET outcome = ? WHERE event = ?", (outcome, key))
        except sqlite3.Error:
            return "outcome-unknown"
        return outcome
