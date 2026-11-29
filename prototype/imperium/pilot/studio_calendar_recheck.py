"""Eligibility for a direct normal Studio owner check of an original event.

The check itself uses the existing Google outcome recovery, never a create.
Only an exact historically reviewed Calendar form and its protected original
operation may receive this convenience route. No provider or model call here.
"""

import sqlite3

from .contracts import ProviderError


def eligible(pilot, db, account, action_id, *, digest=None):
    from .google import _digest
    from .revisions import latest_target
    from .studio_activity import _approved, _local_task
    from .studio_calendar_entry import CREATE, grant_ready, proof
    from .work_status import _recheckable, _visible_task

    try:
        owner = account["id"]
        if pilot.owner_offline or not grant_ready(pilot, owner):
            return False
        task = _visible_task(db, account, action_id)
        if (
            not _recheckable(task)
            or task["state"] != "uncertain"
            or task["args"].get("name") != CREATE
            or "calendar_entry" not in task["args"]
            or latest_target(db, owner, action_id) != action_id
            or (digest is not None and digest != task["action_digest"])
        ):
            return False
        raw = db.execute("SELECT * FROM tasks WHERE id=? AND account_id=?", (action_id, owner)).fetchone()
        if (
            raw is None
            or (local := _local_task(db, owner, raw, pilot.store.clock())) is None
            or not _approved(db, local)
        ):
            return False
        args = task["args"]
        event = args["local_review"]["event_id"]
        source = db.execute(
            "SELECT content,created,intake_timezone FROM messages WHERE account_id=? AND event_id=? AND role='user'",
            (owner, event),
        ).fetchone()
        if source is None or args["calendar_entry"] != proof(
            owner, event, source["content"], source["created"], source["intake_timezone"], args["arguments"]
        ):
            return False
        tokens = pilot.local_token_store
        status = tokens.status(owner, timeout=0.05)
        if status.get("connected") is not True or type(status.get("subject")) is not str:
            return False
        original_digest = _digest(
            {"operation": CREATE, "args": args["arguments"], "subject": status["subject"]}
        )
        return tokens.operation(owner, action_id, original_digest) is not None
    except (ProviderError, sqlite3.Error, KeyError, TypeError, ValueError, AttributeError, OSError):
        return False
