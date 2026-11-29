"""Read-only current local Studio listening-only presentation state.

This closed projection carries no transcript, memory, authority, work
command or new resume endpoint. The existing canonical owner control
remains the only action when the UI's Resume button is used.
"""

from __future__ import annotations

import sqlite3


PROTOCOL = "vance-studio-listening-v1"
MAX_SERIAL = 2**53 - 1


def frame(active, scope, generation):
    if type(active) is not bool or any(
        type(value) is not int or not 0 <= value <= MAX_SERIAL for value in (scope, generation)
    ):
        raise ValueError("studio-listening-frame")
    return {"protocol": PROTOCOL, "active": active, "scope": scope, "generation": generation}


def current(session, generation):
    """Return only a positively marked, current authenticated Studio state.

    Session scope is read under the same current session guard; old contexts
    do not get the new context's listening state. Caller still binds the
    enclosing reply/control frame to the same generation and browser request.
    """
    if (
        type(generation) is not int
        or not 0 <= generation <= MAX_SERIAL
        or session._carrier_live is not None
        or session._transport_live is None
        or session.crew_profile
    ):
        return None
    try:
        with session.lock:
            if not session.current(generation):
                return None
            with session.store.read_db(timeout=0.05) as db:
                origin = db.execute(
                    "SELECT mode FROM studio_session_origins WHERE session_id=?", (session.id,)
                ).fetchone()
                if origin is None or origin[0] != ("offline" if session.owner_offline else "normal"):
                    return None
                scope = session.context_generation(db)
                return frame(session.listening_only(scope), scope, generation)
    except (sqlite3.Error, ValueError):
        return None
