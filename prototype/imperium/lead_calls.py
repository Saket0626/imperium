"""Local admission and dispatch for calls to a configured business owner."""
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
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
class WaitingCaller:
    business: str
    source: str
    call_id: str
    expires_at: datetime


@dataclass(frozen=True)
class OwnerLeg:
    attempt: str
    owner: str
    destination: str
    leg: str


@dataclass(frozen=True)
class OwnerApproval(OwnerLeg):
    """Explicit acceptance received from the privately briefed owner leg."""

    challenge: str


@dataclass(frozen=True)
class TransferReceipt:
    business: str
    source: str
    call_id: str
    attempt: str
    owner: str
    destination: str
    revision: str
    outcome: str
    owner_leg: str = ""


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
    allow_transfer: bool = False

    def __post_init__(self):
        if (not all(type(value) is str and _ID.fullmatch(value) for value in (
                self.business, self.source, self.owner, self.destination, self.revision))
                or not all(type(value) is int for value in (self.start_hour, self.end_hour, self.cooldown_seconds))
                or not 0 <= self.start_hour < self.end_hour <= 24
                or not 0 <= self.cooldown_seconds <= 86400
                or type(self.allow_transfer) is not bool):
            raise ValueError("invalid lead-call grant")
        ZoneInfo(self.zone)


class LeadCalls:
    """The verifier authenticates ingress; dispatch calls the supplied fence before dialing."""

    def __init__(self, database, *, verify, authorized, dispatch, clock, transfer=None):
        self._verify, self._authorized, self._dispatch, self._clock = verify, authorized, dispatch, clock
        self._database = Path(database)
        self._transfer = transfer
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
            db.execute("""CREATE TABLE IF NOT EXISTS transfer_attempts (
                event TEXT PRIMARY KEY, binding TEXT NOT NULL, joined_leg TEXT
            )""")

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

        current = lambda: self._grant_current(grant)
        outcome = "not-dispatched"
        if current():
            try:
                result = self._dispatch(grant, key, _KINDS[event.kind], current)
                outcome = result if type(result) is str and result in _OUTCOMES else "outcome-unknown"
            except Exception:
                outcome = "outcome-unknown"
        return self._finish(key, outcome)

    def _grant_current(self, grant):
        try:
            latest = self._authorized(grant.business, grant.source)
            now = self._clock()
            return (type(latest) is LeadCallGrant and latest == grant and now.utcoffset() is not None
                    and grant.start_hour <= now.astimezone(ZoneInfo(grant.zone)).hour < grant.end_hour)
        except Exception:
            return False

    def reconcile_transfer(self, ingress):
        """Record verified terminal evidence without dialing, joining, or notifying."""
        try:
            receipt = self._verify(ingress)
            if (type(receipt) is not TransferReceipt
                    or not all(type(value) is str and _ID.fullmatch(value) for value in (
                        receipt.business, receipt.source, receipt.call_id, receipt.owner,
                        receipt.destination, receipt.revision))
                    or type(receipt.outcome) is not str
                    or receipt.outcome not in {"transferred", "transfer-failed", "no-answer", "declined", "timed-out"}
                    or type(receipt.owner_leg) is not str):
                return "refused"
            key = self._digest("waiting-caller", receipt.business, receipt.source, receipt.call_id)
            if type(receipt.attempt) is not str or receipt.attempt != key:
                return "refused"
            binding = self._digest(receipt.owner, receipt.destination, receipt.revision)
        except Exception:
            return "refused"
        try:
            with closing(sqlite3.connect(self._database)) as db, db:
                db.execute("BEGIN IMMEDIATE")
                row = db.execute("SELECT binding, joined_leg FROM transfer_attempts WHERE event = ?",
                                 (key,)).fetchone()
                if row is None or row[0] != binding:
                    return "refused"
                if receipt.outcome in {"transferred", "transfer-failed"}:
                    if not _ID.fullmatch(receipt.owner_leg) or row[1] != self._digest(receipt.owner_leg):
                        return "refused"
                elif row[1] is not None or receipt.owner_leg:
                    return "refused"
                prior = db.execute("SELECT outcome FROM lead_calls WHERE event = ?", (key,)).fetchone()
                if prior is None:
                    return "refused"
                if prior[0] != "outcome-unknown":
                    return "duplicate-" + prior[0] if prior[0] == receipt.outcome else "outcome-conflict"
                db.execute("UPDATE lead_calls SET outcome = ? WHERE event = ?", (receipt.outcome, key))
                return receipt.outcome
        except sqlite3.Error:
            return "receipt-unavailable"

    def receive_waiting_caller(self, ingress):
        """Reserve one handoff, brief the isolated owner leg, and await explicit acceptance.

        The adapter must prove the owner leg is isolated before briefing and
        authenticate acceptance from that leg for the new challenge. Each provider operation must
        recheck the supplied authorization callback immediately before acting.
        """
        try:
            if not all(callable(getattr(self._transfer, operation, None)) for operation in (
                    "waiting", "inform", "dial", "brief_owner", "await_owner_approval", "join", "release_unjoined")):
                return "refused"
            caller = self._verify(ingress)
            if (type(caller) is not WaitingCaller or not all(type(value) is str and _ID.fullmatch(value)
                    for value in (caller.business, caller.source, caller.call_id))
                    or type(caller.expires_at) is not datetime or caller.expires_at.utcoffset() is None):
                return "refused"
            grant = self._authorized(caller.business, caller.source)
            if (type(grant) is not LeadCallGrant or not grant.allow_transfer
                    or (grant.business, grant.source) != (caller.business, caller.source)):
                return "refused"
            now = self._clock()
            if now.utcoffset() is None or now >= caller.expires_at:
                return "expired"
            now = now.astimezone(timezone.utc)
        except Exception:
            return "refused"
        key = self._digest("waiting-caller", caller.business, caller.source, caller.call_id)
        event = LeadEvent(caller.business, caller.source, caller.call_id, "waiting-caller")
        try:
            prior = self._reserve(event, grant, key, now)
        except sqlite3.Error:
            return "receipt-unavailable"
        if prior:
            return prior

        def current():
            try:
                return (self._clock() < caller.expires_at and self._grant_current(grant)
                        and self._transfer.waiting(caller) is True)
            except Exception:
                return False

        outcome = "caller-unavailable"
        answered_leg = None
        if current():
            try:
                self._transfer.inform(caller, "I’ll check whether the owner is available.")
                if current():
                    with closing(sqlite3.connect(self._database)) as db, db:
                        binding = self._digest(grant.owner, grant.destination, grant.revision)
                        db.execute("INSERT INTO transfer_attempts VALUES (?, ?, NULL)", (key, binding))
                    owner = self._transfer.dial(grant, key, current)
                    outcome = owner if type(owner) is str and owner in {
                        "no-answer", "declined", "timed-out", "not-dispatched",
                    } else "outcome-unknown"
                    if (type(owner) is OwnerLeg and (owner.attempt, owner.owner, owner.destination)
                            == (key, grant.owner, grant.destination)
                            and type(owner.leg) is str and _ID.fullmatch(owner.leg)
                            and owner.leg != caller.call_id):
                        answered_leg = owner
                        outcome = self._brief_and_bridge(caller, grant, owner, current)
            except Exception:
                outcome = "outcome-unknown"
        if answered_leg is not None and outcome != "transferred":
            try:
                # The adapter releases only a leg it can still prove is unjoined.
                self._transfer.release_unjoined(answered_leg)
            except Exception:
                outcome = "outcome-unknown"
        outcome = self._finish(key, outcome)
        if outcome not in ("transferred", "caller-unavailable", "outcome-unknown") and current():
            try:
                self._transfer.inform(caller, "The owner could not join this call.")
            except Exception:
                pass
        return outcome

    def _brief_and_bridge(self, caller, grant, owner, current):
        if not current():
            return "caller-unavailable"
        briefed = self._transfer.brief_owner(
            owner, "A caller is waiting. Confirm if you want to take the call.", current)
        if not current():
            return "caller-unavailable"
        if briefed is not True:
            return "brief-unavailable"
        challenge = secrets.token_hex(16)
        approval = self._transfer.await_owner_approval(owner, challenge, current)
        if type(approval) is str and approval in {"declined", "timed-out"}:
            return approval
        if type(approval) is not OwnerApproval or approval != OwnerApproval(
                owner.attempt, owner.owner, owner.destination, owner.leg, challenge):
            return "outcome-unknown"
        if not current():
            return "caller-unavailable"
        with closing(sqlite3.connect(self._database)) as db, db:
            updated = db.execute(
                "UPDATE transfer_attempts SET joined_leg = ? WHERE event = ? AND EXISTS "
                "(SELECT 1 FROM lead_calls WHERE event = ? AND outcome = 'outcome-unknown')",
                (self._digest(owner.leg), owner.attempt, owner.attempt),
            ).rowcount
        if not updated:
            return "outcome-unknown"
        joined = self._transfer.join(caller, grant, approval, current)
        return joined if type(joined) is str and joined in {
            "transferred", "transfer-failed", "caller-unavailable",
        } else "outcome-unknown"

    def _finish(self, key, outcome):
        try:
            with closing(sqlite3.connect(self._database)) as db, db:
                db.execute("UPDATE lead_calls SET outcome = ? WHERE event = ? AND outcome = 'outcome-unknown'",
                           (outcome, key))
                row = db.execute("SELECT outcome FROM lead_calls WHERE event = ?", (key,)).fetchone()
        except sqlite3.Error:
            return "outcome-unknown"
        return row[0] if row else "outcome-unknown"
