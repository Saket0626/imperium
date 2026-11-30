"""Exact existing human-priority resume admission for the local Studio UI."""

from .studio_dialogue_erase import _no_concurrent_owner_context
from .studio_reference_shelf import _ERRORS, _serial, _time


def current(session, scope, generation):
    """Read-only admission; existing turn rechecks expected scope and priority."""
    if (
        not _serial(scope)
        or not _serial(generation)
        or generation != session.generation
        or not (session.owner_offline or session.crew_profile)
        or session._transport_live is None
        or session._carrier_live is not None
        or session.busy
        or session.playback_offer is not None
        or session._pending_prefix is not None
        or session._repeat_active
    ):
        return False
    try:
        with session.store.read_db(timeout=0.05) as db:
            if not session._valid(db):
                return False
            now = session.store.clock()
            if not _time(now):
                return False
            row = db.execute(
                "SELECT context,enabled,muted,generation FROM company_state WHERE account_id=?",
                (session.account_id,),
            ).fetchone()
            if row is None or row["muted"] != 1 or row["generation"] != scope:
                return False
            if session.crew_profile:
                return True  # Existing exact operator acknowledgement barrier remains authoritative.
            origin = db.execute(
                "SELECT mode FROM studio_session_origins WHERE session_id=?", (session.id,)
            ).fetchone()
            return bool(
                origin is not None
                and origin[0] == "offline"
                and (not row["enabled"] or row["context"] in ("personal", "habitat"))
                and _no_concurrent_owner_context(db, session, now)
            )
    except _ERRORS:
        return False
