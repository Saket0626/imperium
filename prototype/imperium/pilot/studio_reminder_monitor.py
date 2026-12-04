"""A deliberately read-only monitor for local, exactly reviewed reminders.

An explicitly opened local desktop monitor can show one generic attention cue
when Studio is closed. It neither advances nor acknowledges the reminder
journal, creates a delivery task, nor retains reminder content. The real
authenticated Studio remains the only place to read or settle a reminder.
"""

from contextlib import closing
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import sqlite3
import time
from typing import Literal

from .policy import contact_decision
from .studio_reminders import MAX_ACTIVE, _payload
from .studio_reminder_snooze import current as current_snooze
from .contracts import ProviderError


Status = Literal["idle", "ready", "unavailable", "retired"]
_ACCOUNT = re.compile(r"[A-Za-z0-9_-]{1,64}\Z")


def database_from_config(path: Path) -> Path:
    """Read only the existing version and state directory, not any secret."""
    try:
        path = path.resolve(strict=True)
        value = json.loads(path.read_text(encoding="utf-8-sig"))
        if type(value) is not dict or type(value.get("version")) is not int or value["version"] != 1:
            raise ValueError
        directory = value.get("state_directory", ".vance")
        if type(directory) is not str or not directory:
            raise ValueError
        return (path.parent / directory / "pilot.sqlite3").resolve(strict=True)
    except (ValueError, OSError, TypeError, UnicodeError):
        raise ValueError("owner-state-unavailable") from None


def _read_only(path):
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0.05)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        return db
    except BaseException:
        db.close()
        raise


def _file_identity(path):
    info = path.stat()
    if not path.is_file():
        raise ValueError("owner-state-unavailable")
    return info.st_dev, info.st_ino


def _account_row(db, account_id):
    return db.execute(
        "SELECT id,owner,number,provider_account,sms_provider,enabled,provisioned,epoch,created,preferences "
        "FROM accounts WHERE id=?",
        (account_id,),
    ).fetchone()


def _fingerprint(row):
    if (
        row is None
        or row["enabled"] != 1
        or row["provisioned"] != 1
        or row["sms_provider"] not in {"bandwidth", "twilio"}
        or type(row["epoch"]) is not int
        or row["epoch"] < 0
    ):
        return None
    # Do not retain or expose phone numbers or provider account identifiers.
    # The locally selected verified route and epoch must remain unchanged for
    # the life of this opt-in monitor, even on a backup/re-registration race.
    identity = [
        row[key] for key in ("id", "owner", "number", "provider_account", "sms_provider", "epoch", "created")
    ]
    return sha256(json.dumps(identity, separators=(",", ":")).encode()).digest()


class ReminderMonitor:
    """One explicitly admitted owner monitor; no automatic rebinding on change."""

    def __init__(self, database: Path, account_id: str):
        if type(account_id) is not str or not _ACCOUNT.fullmatch(account_id):
            raise ValueError("owner-state-unavailable")
        try:
            self._database = database.resolve(strict=True)
            self._file = _file_identity(self._database)
            self._account = account_id
            with closing(_read_only(self._database)) as db:
                self._owner = _fingerprint(_account_row(db, account_id))
            if self._owner is None or _file_identity(self._database) != self._file:
                raise ValueError
        except (sqlite3.Error, OSError, ValueError, UnicodeError):
            raise ValueError("owner-state-unavailable") from None
        self._retired = False

    def launch_binding(self) -> str:
        """Opaque current admission identity for the exact local Essentials launch.

        Only the stored DB/owner identity is carried to the launcher, not a
        reminder, count, due time, owner phone, or account/provider record.
        The launcher independently reconstructs it under its existing locks.
        This fingerprint is a context fence, never credential or authority.
        """
        if self._retired or self._owner is None:
            raise ValueError("owner-state-unavailable")
        return sha256(json.dumps(
            [str(self._database), self._file, self._account, self._owner.hex()],
            separators=(",", ":"),
        ).encode()).hexdigest()

    def poll(self, *, now: float | None = None) -> Status:
        """Return only an attention state, never counts, IDs, text or timings.

        A scheduled-and-due row is eligible even when no Studio process is
        running. Opening Studio later journals the exact due occurrence in its
        existing writer. A monitor must not simulate or acknowledge delivery.
        """
        if self._retired:
            return "retired"
        now = time.time() if now is None else now
        if type(now) not in {int, float} or not math.isfinite(now):
            return "unavailable"
        try:
            if _file_identity(self._database) != self._file:
                self._retired = True
                return "retired"
            with closing(_read_only(self._database)) as db:
                account = _account_row(db, self._account)
                if _fingerprint(account) != self._owner:
                    self._retired = True
                    return "retired"
                state = db.execute(
                    "SELECT enabled,muted FROM company_state WHERE account_id=?", (self._account,)
                ).fetchone()
                if state is not None and (state["enabled"] or state["muted"]):
                    return "idle"
                # Apply the same text-equivalent contact gate as Studio. No
                # urgency inference or exception is granted by a reminder.
                prefs = json.loads(account["preferences"])
                if not contact_decision(prefs, now, channel="sms")["allowed"]:
                    return "idle"
                if not db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='studio_reminders'"
                ).fetchone():
                    return "idle"
                rows = db.execute(
                    "SELECT * FROM studio_reminders WHERE account_id=? AND epoch=? "
                    "AND state IN ('scheduled','due') AND due_at<=? AND notify_until>? "
                    "ORDER BY due_at,action_id LIMIT ?",
                    (self._account, account["epoch"], now, now, MAX_ACTIVE),
                )
                # Reuse the exact review, receipt, erasure and privacy checks.
                # The temporary value is not returned, stored or logged.
                status: Status = (
                    "ready"
                    if any(
                        _payload(db, row) is not None and not current_snooze(db, row, now).active
                        for row in rows
                    )
                    else "idle"
                )
            if _file_identity(self._database) != self._file:
                self._retired = True
                return "retired"
            return status
        except (
            sqlite3.Error,
            OSError,
            ValueError,
            TypeError,
            KeyError,
            AttributeError,
            UnicodeError,
            ProviderError,
        ):
            # Busy, unreadable or corrupt snapshots must clear a previous cue.
            return "unavailable"
