"""Keep read-only SQLite handles for one socket without keeping a snapshot."""

from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
import sqlite3


_READERS: ContextVar[dict[tuple[str, float], sqlite3.Connection] | None] = ContextVar(
    "sqlite_readers", default=None
)


@contextmanager
def scoped_readers():
    idle: dict[tuple[str, float], sqlite3.Connection] = {}
    token = _READERS.set(idle)
    try:
        yield
    finally:
        _READERS.reset(token)
        for db in idle.values():
            db.close()


@contextmanager
def read_connection(path: str | Path, *, timeout: float, snapshot: bool = True):
    idle = _READERS.get()
    key = str(path), timeout
    # Remove the handle during a read. Nested checks need their own snapshot.
    db = idle.pop(key, None) if idle is not None else None
    if db is None:
        db = sqlite3.connect(Path(path).absolute().as_uri() + "?mode=ro", uri=True, timeout=timeout)
        db.row_factory = sqlite3.Row
    try:
        with db:
            if snapshot:
                db.execute("BEGIN")
            yield db
    except BaseException:
        db.close()
        raise
    else:
        if idle is None or key in idle:
            db.close()
        else:
            idle[key] = db
