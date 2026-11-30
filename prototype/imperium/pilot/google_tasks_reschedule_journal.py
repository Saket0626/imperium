"""Protected one-shot exact date correction journal; no external authority."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import sqlite3

from cryptography.fernet import Fernet, InvalidToken

from . import google_tasks_reschedule_provider as p, google_tasks_provider as read
from .google_tasks_create_provider import _digest, _json
from .contracts import ProviderError


_STATES = {
    "prepared",
    "issuing",
    "not-dispatched",
    "rejected",
    "uncertain",
    "accepted",
    "verified",
    "observed",
    "erased",
}
_FIELDS = {
    "binding",
    "state",
    "accepted_etag",
    "accepted_updated_at",
    "observed_etag",
    "observed_updated_at",
    "first_verified_at",
    "last_verified_at",
    "receipt_digest",
}


class TaskRescheduleJournal:
    _FILENAME = "google-tasks-reschedule-operations.sqlite3"

    def __init__(self, directory, key):
        try:
            self._cipher = Fernet(key.encode("ascii") if type(key) is str else key)
        except (ValueError, TypeError, UnicodeError):
            raise ProviderError("tasks-reschedule-journal-key-invalid") from None
        try:
            directory = Path(directory)
            if directory.is_symlink():
                raise OSError()
            directory.mkdir(parents=True, exist_ok=True, mode=0o700)
            if os.name != "nt":
                directory.chmod(0o700)
            self.path = directory / self._FILENAME
            if self.path.is_symlink():
                raise OSError()
            with self._db() as db:
                db.execute("""CREATE TABLE IF NOT EXISTS reschedule_operations(
                    operation_key TEXT PRIMARY KEY, review_key TEXT NOT NULL UNIQUE, source_key TEXT NOT NULL,
                    digest TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('prepared','issuing','not-dispatched','rejected','uncertain','accepted','verified','observed','erased')),
                    payload BLOB, CHECK((state='erased' AND payload IS NULL) OR (state!='erased' AND payload IS NOT NULL)))""")
                # Unresolved or completed correction cannot start another by
                # changing operation/review ID. Only known not-dispatched or
                # an explicit conditional rejection releases that source.
                db.execute(
                    "CREATE UNIQUE INDEX IF NOT EXISTS reschedule_one_source ON reschedule_operations(source_key) WHERE state NOT IN ('not-dispatched','rejected')"
                )
            if os.name != "nt":
                self.path.chmod(0o600)
        except OSError:
            raise ProviderError("tasks-reschedule-journal-unavailable") from None

    @contextmanager
    def _db(self):
        db = None
        try:
            if self.path.is_symlink():
                raise OSError()
            db = sqlite3.connect(self.path, timeout=5)
            db.execute("PRAGMA synchronous=FULL")
            db.execute("PRAGMA secure_delete=ON")
            with db:
                yield db
        except (sqlite3.Error, OSError):
            raise ProviderError("tasks-reschedule-journal-unavailable") from None
        finally:
            if db is not None:
                db.close()

    @staticmethod
    def _keys(approval):
        if type(approval) is not p.TaskRescheduleApproval:
            raise ProviderError("tasks-reschedule-exact-review-required")
        p._id(approval.operation_id)
        p._id(approval.session_id)
        p._id(approval.review_id)
        return (
            _digest([approval.account_id, approval.operation_id]),
            _digest([approval.account_id, approval.session_id, approval.review_id]),
            _digest(
                [
                    approval.account_id,
                    approval.preview.source.subject,
                    approval.preview.source.tasklist_id,
                    approval.preview.source.task_id,
                ]
            ),
            approval.digest,
        )

    def _encode(self, value):
        try:
            raw = _json(value)
            if len(raw) > 16384:
                raise ValueError()
            return self._cipher.encrypt(raw)
        except (TypeError, ValueError, UnicodeError):
            raise ProviderError("tasks-reschedule-journal-invalid") from None

    def _decode(self, approval, row):
        if tuple(row[:4]) != self._keys(approval) or row[4] not in _STATES:
            raise ProviderError("tasks-reschedule-operation-reused")
        if row[4] == "erased":
            raise ProviderError("tasks-reschedule-content-erased", uncertain=True)
        try:
            if type(row[5]) is not bytes or len(row[5]) > 24576:
                raise ValueError()
            value = json.loads(self._cipher.decrypt(row[5]))
            if (
                type(value) is not dict
                or set(value) != _FIELDS
                or value["binding"] != approval.binding()
                or value["state"] != row[4]
            ):
                raise ValueError()
            state = value["state"]
            accepted = (value["accepted_etag"], value["accepted_updated_at"])
            observed = (
                value["observed_etag"],
                value["observed_updated_at"],
                value["first_verified_at"],
                value["last_verified_at"],
                value["receipt_digest"],
            )
            if state in ("accepted", "verified"):
                p._etag(accepted[0])
                read._timestamp(accepted[1])
            elif accepted != (None, None):
                raise ValueError()
            if state in ("verified", "observed"):
                p._etag(observed[0])
                read._timestamp(observed[1])
                read._timestamp(observed[2])
                read._timestamp(observed[3])
                if not read._matches(observed[4], read._HASH):
                    raise ValueError()
                if state == "verified" and accepted != observed[:2]:
                    raise ValueError()
            elif observed != (None, None, None, None, None):
                raise ValueError()
            return value
        except (InvalidToken, ProviderError, ValueError, KeyError, TypeError, UnicodeError):
            raise ProviderError("tasks-reschedule-journal-invalid", uncertain=True) from None

    def _row(self, db, approval):
        return db.execute(
            "SELECT operation_key,review_key,source_key,digest,state,payload FROM reschedule_operations WHERE operation_key=?",
            (self._keys(approval)[0],),
        ).fetchone()

    def prepare(self, approval):
        key, review, source, digest = self._keys(approval)
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = self._row(db, approval)
            if row is not None:
                value = self._decode(approval, row)
                raise ProviderError(
                    "tasks-reschedule-operation-already-recorded",
                    uncertain=value["state"] in ("issuing", "uncertain", "accepted"),
                )
            if db.execute("SELECT 1 FROM reschedule_operations WHERE review_key=?", (review,)).fetchone():
                raise ProviderError("tasks-reschedule-approval-reused")
            if db.execute(
                "SELECT 1 FROM reschedule_operations WHERE source_key=? AND state NOT IN ('not-dispatched','rejected')",
                (source,),
            ).fetchone():
                raise ProviderError("tasks-reschedule-source-already-recorded", uncertain=True)
            value = {
                "binding": approval.binding(),
                "state": "prepared",
                **{field: None for field in _FIELDS - {"binding", "state"}},
            }
            db.execute(
                "INSERT INTO reschedule_operations VALUES(?,?,?,?,'prepared',?)",
                (key, review, source, digest, self._encode(value)),
            )

    def _transition(self, approval, previous, target, *, etag=None, updated=None, at=None, receipt=None):
        key = self._keys(approval)[0]
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = self._row(db, approval)
            if row is None:
                raise ProviderError("tasks-reschedule-journal-missing", uncertain=True)
            value = self._decode(approval, row)
            if value["state"] not in previous:
                raise ProviderError("tasks-reschedule-journal-state-changed", uncertain=True)
            if target == "accepted":
                p._etag(etag)
                read._timestamp(updated)
                value |= {"accepted_etag": etag, "accepted_updated_at": updated}
            elif target in ("verified", "observed"):
                p._etag(etag)
                read._timestamp(updated)
                read._timestamp(at)
                if not read._matches(receipt, read._HASH):
                    raise ProviderError("tasks-reschedule-journal-receipt-invalid", uncertain=True)
                if target == "verified" and (value["accepted_etag"], value["accepted_updated_at"]) != (
                    etag,
                    updated,
                ):
                    raise ProviderError("tasks-reschedule-journal-receipt-invalid", uncertain=True)
                if target == "observed" and (value["accepted_etag"], value["accepted_updated_at"]) != (
                    None,
                    None,
                ):
                    raise ProviderError("tasks-reschedule-journal-receipt-invalid", uncertain=True)
                if value["state"] in ("verified", "observed") and (
                    value["observed_etag"],
                    value["observed_updated_at"],
                ) != (etag, updated):
                    raise ProviderError("tasks-reschedule-journal-receipt-invalid", uncertain=True)
                value |= {
                    "observed_etag": etag,
                    "observed_updated_at": updated,
                    "first_verified_at": value["first_verified_at"] or at,
                    "last_verified_at": at,
                    "receipt_digest": receipt,
                }
            value["state"] = target
            db.execute(
                "UPDATE reschedule_operations SET state=?,payload=? WHERE operation_key=?",
                (target, self._encode(value), key),
            )

    def issuing(self, approval):
        self._transition(approval, {"prepared"}, "issuing")

    def not_dispatched(self, approval, *, issuing=False):
        self._transition(approval, {"issuing"} if issuing else {"prepared"}, "not-dispatched")

    def rejected(self, approval):
        self._transition(approval, {"issuing"}, "rejected")

    def uncertain(self, approval):
        self._transition(approval, {"issuing"}, "uncertain")

    def accepted(self, approval, etag, updated):
        self._transition(approval, {"issuing"}, "accepted", etag=etag, updated=updated)

    def verified(self, approval, outcome, etag, updated, at, receipt):
        if outcome not in ("verified", "observed"):
            raise ProviderError("tasks-reschedule-journal-receipt-invalid", uncertain=True)
        previous = {"accepted", "verified"} if outcome == "verified" else {"issuing", "uncertain", "observed"}
        self._transition(approval, previous, outcome, etag=etag, updated=updated, at=at, receipt=receipt)

    def status(self, approval):
        with self._db() as db:
            row = self._row(db, approval)
            if row is None:
                return None
            value = self._decode(approval, row)
            return {field: value[field] for field in _FIELDS - {"binding"}}

    @staticmethod
    def _binding_approval(raw):
        preview = dict(raw["preview"])
        if preview.pop("namespace") != p.NAMESPACE or preview.pop("operation") != p.RESCHEDULE:
            raise ValueError()
        source = p.TaskSource(**preview.pop("source"))
        return p.TaskRescheduleApproval(
            raw["operation_id"],
            p.ReschedulePreview(source=source, **preview),
            raw["approved_at"],
            raw["expires_at"],
        )

    def recover(self, account_id, operation_id):
        """Exact original review recovery only; no authority or resend."""
        if not read._matches(account_id, read._ACCOUNT):
            raise ProviderError("tasks-reschedule-exact-review-required")
        key = _digest([account_id, p._id(operation_id)])
        with self._db() as db:
            row = db.execute(
                "SELECT operation_key,review_key,source_key,digest,state,payload FROM reschedule_operations WHERE operation_key=?",
                (key,),
            ).fetchone()
            if row is None:
                return None
            if row[4] == "erased":
                raise ProviderError("tasks-reschedule-content-erased", uncertain=True)
            try:
                if type(row[5]) is not bytes or len(row[5]) > 24576:
                    raise ValueError()
                raw = json.loads(self._cipher.decrypt(row[5]))["binding"]
                approval = self._binding_approval(raw)
                if approval.account_id != account_id or approval.operation_id != operation_id:
                    raise ValueError()
                self._decode(approval, row)
                return approval
            except (InvalidToken, ProviderError, ValueError, KeyError, TypeError, UnicodeError):
                raise ProviderError("tasks-reschedule-journal-invalid", uncertain=True) from None

    def erase(self, approval):
        """Local receipt removal only; permanent replay/source fence remains."""
        key = self._keys(approval)[0]
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = self._row(db, approval)
            if row is None:
                return False
            value = self._decode(approval, row)
            if value["state"] in ("prepared", "issuing", "accepted", "uncertain"):
                raise ProviderError("tasks-reschedule-journal-active", uncertain=True)
            # A known rejected/not-dispatched record can coexist with a later
            # review of the same source. Do not forge a source fence in that
            # case; only a verified/observed correction is erasable here.
            if value["state"] not in ("verified", "observed"):
                raise ProviderError("tasks-reschedule-journal-unverified")
            db.execute(
                "UPDATE reschedule_operations SET state='erased',payload=NULL WHERE operation_key=?", (key,)
            )
            return True
