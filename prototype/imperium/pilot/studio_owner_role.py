"""Exact held process-role proof for authenticated owner Studio session recovery.

No saved PID, process termination, task/approval/epoch authority or provider access.
"""

from hashlib import sha256
import math
import os
from pathlib import Path
import re
import secrets
import stat

from .store import encode
from .supervision import RuntimeLock


SCHEMA = """
CREATE TABLE IF NOT EXISTS studio_owner_role_sessions (
 session_id TEXT PRIMARY KEY REFERENCES local_voice_sessions(id),
 account_id TEXT NOT NULL REFERENCES accounts(id), lock_identity TEXT NOT NULL
);
"""
_RECORD = re.compile(rb"vance-owner-studio-lock-v1:[0-9a-f]{64}\Z")


class OwnerStudioRole:
    """A role held through the authenticated browser's private session cleanup."""

    def __init__(self, store, account):
        self.store, self.account = store, account
        self.database = Path(store.path).resolve()
        path_digest = sha256(encode([str(self.database), account]).encode()).hexdigest()
        self.lock = RuntimeLock(self.database.parent / "runtime" / f"owner-studio-{path_digest}.lock")
        self.marker = None

    def _identity(self):
        """Read exact current held file identity and persistent nonce; fail closed."""
        stream = self.lock.stream
        if stream is None or stream.closed:
            return None
        try:
            handle = os.fstat(stream.fileno())
            path = os.stat(self.lock.path, follow_symlinks=False)
            if (
                not stat.S_ISREG(handle.st_mode)
                or not stat.S_ISREG(path.st_mode)
                or handle.st_dev <= 0
                or handle.st_ino <= 0
                or (handle.st_dev, handle.st_ino) != (path.st_dev, path.st_ino)
            ):
                return None
            stream.seek(0)
            record = stream.read(128)
            if not _RECORD.fullmatch(record):
                return None
            return sha256(
                encode(
                    [str(self.database), self.account, handle.st_dev, handle.st_ino, record.decode("ascii")]
                ).encode()
            ).hexdigest()
        except (OSError, ValueError, UnicodeError):
            return None

    def claim(self):
        """One nonblocking role, shared by normal and Offline owner Studio."""
        try:
            if not self.lock.acquire():
                return False
            # RuntimeLock initializes a new file with exactly one byte. Do not
            # overwrite malformed existing records; such a role has no recovery
            # marker and cannot retire any previous row.
            stream = self.lock.stream
            stream.seek(0)
            if stream.read(128) == b"0":
                stream.seek(0)
                stream.truncate()
                stream.write(b"vance-owner-studio-lock-v1:" + secrets.token_hex(32).encode("ascii"))
                stream.flush()
                os.fsync(stream.fileno())
            self.marker = self._identity()
            return True
        except (OSError, ValueError):
            self.close()
            return False

    def current(self, store, account):
        return (
            self.lock.stream is not None
            and self.store is store
            and self.account == account
            and Path(store.path).resolve() == self.database
        )

    def retire_prior(self, db, session, now):
        """Under the caller's BEGIN IMMEDIATE and positive current owner role.

        Only exact previous sessions positively marked with this never-replaced
        role file are eligible. Unmarked, foreign, different-file or legacy
        rows are not touched. An issued action is separate from its local reply.
        """
        if not self.current(session.store, session.account_id):
            raise ValueError("owner-studio-role-unavailable")
        if self.marker is None:
            return 0
        if self._identity() != self.marker:
            raise ValueError("owner-studio-role-changed")
        account = db.execute(
            "SELECT enabled,provisioned,epoch,sms_provider FROM accounts WHERE id=?", (self.account,)
        ).fetchone()
        if (
            not account
            or not account["enabled"]
            or not account["provisioned"]
            or account["epoch"] != session.epoch
            or account["sms_provider"] == "local"
        ):
            raise ValueError("owner-studio-role-current-owner-required")
        rows = db.execute(
            "SELECT s.id FROM local_voice_sessions s JOIN studio_session_origins o ON o.session_id=s.id "
            "JOIN studio_owner_role_sessions r ON r.session_id=s.id AND r.account_id=s.account_id "
            "WHERE s.account_id=? AND s.id!=? AND s.expires>? AND r.lock_identity=? AND o.mode IN ('normal','offline')",
            (self.account, session.id, now, self.marker),
        ).fetchall()
        for row in rows:
            # Recheck the owned file while the same transaction fences changes.
            if self._identity() != self.marker:
                raise ValueError("owner-studio-role-changed")
            prior = row["id"]
            if (
                db.execute(
                    "UPDATE local_voice_sessions SET expires=0 WHERE id=? AND account_id=? AND expires>? "
                    "AND EXISTS(SELECT 1 FROM studio_owner_role_sessions WHERE session_id=? AND account_id=? AND lock_identity=?)",
                    (prior, self.account, now, prior, self.account, self.marker),
                ).rowcount
                != 1
            ):
                raise ValueError("owner-studio-role-changed")
            db.execute(
                "UPDATE local_voice_turns SET state='interrupted',reply=NULL WHERE session_id=? AND account_id=? AND state IN ('generating','ready')",
                (prior, self.account),
            )
        if self._identity() != self.marker:
            raise ValueError("owner-studio-role-changed")
        return len(rows)

    def bind(self, db, session):
        if self.marker is not None:
            if not self.current(session.store, session.account_id) or self._identity() != self.marker:
                raise ValueError("owner-studio-role-changed")
            db.execute(
                "INSERT INTO studio_owner_role_sessions VALUES(?,?,?)",
                (session.id, self.account, self.marker),
            )

    def close(self):
        self.lock.close()
        self.marker = None


def prior_session_wait_seconds(db, session, now):
    """Metadata only for actual owner Studio, no prior IDs or content."""
    if not getattr(session, "owner_studio_role_claimed", False) or session.crew_profile:
        return None
    row = db.execute(
        "SELECT MAX(expires) FROM local_voice_sessions WHERE account_id=? AND id!=? AND expires>?",
        (session.account_id, session.id, now),
    ).fetchone()
    expires = row[0] if row else None
    if type(expires) not in (int, float) or not math.isfinite(expires) or expires <= now:
        return None
    return max(1, min(1800, math.ceil(expires - now)))
