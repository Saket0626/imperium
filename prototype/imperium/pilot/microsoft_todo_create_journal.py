"""Encrypted create-only operation journal; no provider or execution authority.

Prepared/issuing/accepted/verified are durable and distinct. A crash in
issuing cannot prove whether POST happened. Never reissue that operation.
Only an exact persisted provider-created ID is eligible for read reconciliation.
"""

from base64 import urlsafe_b64decode
from contextlib import contextmanager
import json
import hmac
from hashlib import sha256
import os
from pathlib import Path
import sqlite3

from cryptography.fernet import Fernet, InvalidToken

from .contracts import ProviderError
from .microsoft_todo_create_provider import TodoCreateApproval, _digest, _json
from . import microsoft_todo_provider as read

_STATES = {"prepared", "issuing", "not-dispatched", "uncertain", "accepted", "verified", "erased"}


class TodoCreateJournal:
    def __init__(self, directory, key):
        try:
            material = key.encode("ascii") if isinstance(key, str) else key
            self._cipher = Fernet(material)
            self._effect_secret = hmac.digest(
                urlsafe_b64decode(material), b"Microsoft To Do create literal effect v1", "sha256"
            )
        except (ValueError, TypeError, UnicodeError):
            raise ProviderError("todo-create-journal-key-invalid") from None
        try:
            directory = Path(directory)
            if directory.is_symlink():
                raise OSError()
            directory.mkdir(parents=True, exist_ok=True, mode=0o700)
            if os.name != "nt":
                directory.chmod(0o700)
            self.path = directory / "microsoft-todo-create-operations.sqlite3"
            if self.path.is_symlink():
                raise OSError()
            with self._db() as db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("""CREATE TABLE IF NOT EXISTS create_operations(
                    operation_key TEXT PRIMARY KEY, review_key TEXT NOT NULL UNIQUE, effect_key TEXT NOT NULL,
                    digest TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('prepared','issuing','not-dispatched','uncertain','accepted','verified','erased')),
                    payload BLOB, CHECK((state='erased' AND payload IS NULL) OR (state!='erased' AND payload IS NOT NULL)))""")
                db.execute(
                    "CREATE TABLE IF NOT EXISTS journal_identity(id INTEGER PRIMARY KEY CHECK(id=1), proof BLOB NOT NULL)"
                )
                row = db.execute("SELECT proof FROM journal_identity WHERE id=1").fetchone()
                identity = b"VANCE microsoft-todo-create journal v1"
                if row is None:
                    if db.execute("SELECT 1 FROM create_operations LIMIT 1").fetchone() is not None:
                        raise ProviderError("todo-create-journal-key-invalid")
                    db.execute("INSERT INTO journal_identity VALUES(1,?)", (self._cipher.encrypt(identity),))
                else:
                    try:
                        if self._cipher.decrypt(row[0]) != identity:
                            raise ValueError()
                    except (InvalidToken, TypeError, ValueError):
                        raise ProviderError("todo-create-journal-key-invalid") from None
                db.execute(
                    "CREATE INDEX IF NOT EXISTS create_effect_index ON create_operations(effect_key,state)"
                )
            if os.name != "nt":
                self.path.chmod(0o600)
        except OSError:
            raise ProviderError("todo-create-journal-unavailable") from None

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
            raise ProviderError("todo-create-journal-unavailable") from None
        finally:
            if db is not None:
                db.close()

    @staticmethod
    def _keys(approval):
        if type(approval) is not TodoCreateApproval:
            raise ProviderError("todo-create-exact-approval-required")
        return (
            _digest([approval.account_id, approval.operation_id]),
            _digest([approval.account_id, approval.session_id, approval.review_id]),
            approval.digest,
        )

    def _effect(self, approval):
        return hmac.new(
            self._effect_secret,
            _json([approval.account_id, approval.subject, approval.tenant_id, approval.args]),
            sha256,
        ).hexdigest()

    def _encode(self, value):
        try:
            plain = _json(value)
            if len(plain) > 16384:
                raise ValueError()
            return self._cipher.encrypt(plain)
        except (TypeError, ValueError, UnicodeError):
            raise ProviderError("todo-create-journal-invalid") from None

    def _decode(self, approval, row):
        operation_key, review_key, digest = self._keys(approval)
        if (
            row[0] != operation_key
            or row[1] != review_key
            or row[2] != digest
            or row[3] not in _STATES
            or row[5] != self._effect(approval)
        ):
            raise ProviderError("todo-create-operation-reused")
        state = row[3]
        if state == "erased":
            raise ProviderError("todo-create-content-erased", uncertain=True)
        try:
            if type(row[4]) is not bytes or len(row[4]) > 24576:
                raise ValueError()
            value = json.loads(self._cipher.decrypt(row[4]))
            if (
                type(value) is not dict
                or set(value)
                != {"binding", "state", "task_id", "verified_at", "last_verified_at", "receipt_digest"}
                or value["binding"] != approval.binding()
                or value["state"] != state
            ):
                raise ValueError()
            if state in {"accepted", "verified"}:
                read.list_id(value["task_id"])
            elif value["task_id"] is not None:
                raise ValueError()
            if state == "verified":
                read._timestamp(value["verified_at"])
                read._timestamp(value["last_verified_at"])
                if type(value["receipt_digest"]) is not str or not read._HASH.fullmatch(
                    value["receipt_digest"]
                ):
                    raise ValueError()
            elif any(value[key] is not None for key in ("verified_at", "last_verified_at", "receipt_digest")):
                raise ValueError()
            return value
        except (InvalidToken, ValueError, TypeError, UnicodeError, ProviderError):
            raise ProviderError("todo-create-journal-invalid", uncertain=True) from None

    def _row(self, db, approval):
        key, _, _ = self._keys(approval)
        return db.execute(
            "SELECT operation_key,review_key,digest,state,payload,effect_key FROM create_operations WHERE operation_key=?",
            (key,),
        ).fetchone()

    def prepare(self, approval):
        key, review, digest = self._keys(approval)
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = self._row(db, approval)
            if row is not None:
                old = self._decode(approval, row)
                raise ProviderError(
                    "todo-create-operation-already-recorded",
                    uncertain=old["state"] in {"issuing", "accepted", "uncertain"},
                )
            if (
                db.execute("SELECT 1 FROM create_operations WHERE review_key=?", (review,)).fetchone()
                is not None
            ):
                raise ProviderError("todo-create-approval-reused")
            effect = self._effect(approval)
            if (
                db.execute(
                    "SELECT 1 FROM create_operations WHERE effect_key=? AND state IN ('prepared','issuing','accepted','uncertain','erased')",
                    (effect,),
                ).fetchone()
                is not None
            ):
                raise ProviderError("todo-create-literal-unresolved", uncertain=True)
            value = {
                "binding": approval.binding(),
                "state": "prepared",
                "task_id": None,
                "verified_at": None,
                "last_verified_at": None,
                "receipt_digest": None,
            }
            db.execute(
                "INSERT INTO create_operations VALUES(?,?,?,?,'prepared',?)",
                (key, review, effect, digest, self._encode(value)),
            )

    def _transition(self, approval, previous, target, *, task_id=None, verified_at=None, receipt_digest=None):
        key, _, _ = self._keys(approval)
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = self._row(db, approval)
            if row is None:
                raise ProviderError("todo-create-journal-missing", uncertain=True)
            value = self._decode(approval, row)
            if value["state"] not in previous:
                raise ProviderError("todo-create-journal-state-changed", uncertain=True)
            if target in {"accepted", "verified"}:
                read.list_id(task_id)
                if value["task_id"] is not None and value["task_id"] != task_id:
                    raise ProviderError("todo-create-journal-id-changed", uncertain=True)
            first_verified_at = None
            if target == "verified":
                read._timestamp(verified_at)
                if type(receipt_digest) is not str or not read._HASH.fullmatch(receipt_digest):
                    raise ProviderError("todo-create-journal-receipt-invalid", uncertain=True)
                # Preserve first verification timestamp; replace only current proof.
                first_verified_at = value["verified_at"] or verified_at
            value |= {
                "state": target,
                "task_id": task_id,
                "verified_at": first_verified_at,
                "last_verified_at": verified_at,
                "receipt_digest": receipt_digest,
            }
            db.execute(
                "UPDATE create_operations SET state=?,payload=? WHERE operation_key=?",
                (target, self._encode(value), key),
            )

    def issuing(self, approval):
        self._transition(approval, {"prepared"}, "issuing")

    def not_dispatched(self, approval, *, issuing=False):
        self._transition(approval, {"issuing"} if issuing else {"prepared"}, "not-dispatched")

    def uncertain(self, approval):
        self._transition(approval, {"issuing"}, "uncertain")

    def accepted(self, approval, task_id):
        self._transition(approval, {"issuing"}, "accepted", task_id=task_id)

    def verified(self, approval, task_id, verified_at, receipt_digest):
        self._transition(
            approval,
            {"accepted", "verified"},
            "verified",
            task_id=task_id,
            verified_at=verified_at,
            receipt_digest=receipt_digest,
        )

    def status(self, approval):
        """Exact host inspection only. Not exposed to a model or browser directly."""
        with self._db() as db:
            row = self._row(db, approval)
            if row is None:
                return None
            data = self._decode(approval, row)
            return {
                key: data[key]
                for key in ("state", "task_id", "verified_at", "last_verified_at", "receipt_digest")
            }

    def recover(self, account_id, operation_id):
        """Trusted restart host only: recover exact original review, not authority.

        Reconciliation still requires fresh authenticated read-only permission
        and same current independently write-scoped grant.
        """
        if (
            type(account_id) is not str
            or not read._ACCOUNT.fullmatch(account_id)
            or type(operation_id) is not str
            or len(operation_id) != 32
            or any(c not in "0123456789abcdef" for c in operation_id)
        ):
            raise ProviderError("todo-create-exact-approval-required")
        key = _digest([account_id, operation_id])
        with self._db() as db:
            row = db.execute(
                "SELECT operation_key,review_key,digest,state,payload,effect_key FROM create_operations WHERE operation_key=?",
                (key,),
            ).fetchone()
            if row is None:
                return None
            if row[3] == "erased":
                raise ProviderError("todo-create-content-erased", uncertain=True)
            try:
                if type(row[4]) is not bytes or len(row[4]) > 24576:
                    raise ValueError()
                raw = json.loads(self._cipher.decrypt(row[4]))
                value = raw["binding"]
                args = value["args"]
                approval = TodoCreateApproval(
                    value["operation_id"],
                    value["account_id"],
                    value["subject"],
                    value["tenant_id"],
                    value["revision"],
                    value["admission_epoch"],
                    value["task_epoch"],
                    value["session_id"],
                    value["review_id"],
                    args["list_id"],
                    args["title"],
                    args.get("due_utc"),
                    value["approved_at"],
                    value["expires_at"],
                )
                if approval.account_id != account_id or approval.operation_id != operation_id:
                    raise ValueError()
                self._decode(approval, row)
                return approval
            except (
                InvalidToken,
                ValueError,
                TypeError,
                KeyError,
                AttributeError,
                UnicodeError,
                ProviderError,
            ):
                raise ProviderError("todo-create-journal-invalid", uncertain=True) from None

    def erase(self, approval):
        """Erase encrypted content but retain operation/review replay fences."""
        key, _, _ = self._keys(approval)
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = self._row(db, approval)
            if row is None:
                return False
            value = self._decode(approval, row)
            if value["state"] in ("prepared", "issuing"):
                raise ProviderError("todo-create-erase-active")
            db.execute(
                "UPDATE create_operations SET state='erased',payload=NULL WHERE operation_key=?", (key,)
            )
            return True
