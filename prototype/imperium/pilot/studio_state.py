"""Read-only Studio snapshot. No provider requests, grants, or action authority."""

from __future__ import annotations

import json
import re
import sqlite3

from .contracts import ProviderError
from .connection_directory import project as project_connections
from .presence import current_db
from .privacy import blocked
from .profiles import effective_profile, validate_communication
from .read_providers import READ_PROVIDERS, CANVAS, WORKSPACE, read_target
from .store import utc

PROTOCOL = "vance-studio-v1"
_TASK_LIMIT = 12
_OPERATION = re.compile(r"[a-z][a-z0-9_.-]{0,79}")


def _connection(session, account, publication_pending):
    if getattr(session, "owner_offline", False):
        return {
            "state": "unavailable",
            "reason": "Owner offline mode: provider credentials and earlier connected work are not loaded.",
        }
    if session.crew_profile:
        return {"state": "not-configured", "reason": "Local profile; no Google connection is used."}
    token_store = session.pilot.local_token_store
    if publication_pending:
        return {"state": "unavailable", "reason": "Google authorization is changing."}
    if token_store is None:
        return {"state": "unavailable", "reason": "Authorization is not verified in this session."}
    try:
        status = token_store.status(account["id"], timeout=0.05)
    except (ProviderError, OSError, sqlite3.Error):
        return {"state": "unavailable", "reason": "Saved authorization is unavailable."}
    if not status.get("connected"):
        if status.get("reason") not in {"google-not-connected", "google-reconnect-required"}:
            return {"state": "unavailable", "reason": "Saved authorization could not be verified."}
        return {"state": "disconnected", "reason": "No usable saved authorization."}
    from .studio_gmail_inbox import grant_available

    return {
        "state": "connected",
        "reason": "Saved authorization; provider reachability was not checked.",
        "unread_review_available": grant_available(session, status),
    }


def _canvas_connection(session):
    manager = getattr(session.pilot, "canvas_manager", None)
    if manager is None or session.crew_profile:
        return None
    try:
        status = manager.status(session.account_id)
    except (ProviderError, OSError, sqlite3.Error):
        return {"state": "unavailable", "reason": "Saved Canvas authorization is unavailable."}
    if status.get("connected") is True and session.store.read_connection_current(
        "canvas", session.account_id, status.get("revision"), status.get("epoch")
    ):
        return {
            "state": "connected",
            "reason": "Saved Canvas read authorization; provider reachability was not checked.",
        }
    if status.get("connected") is not True and status.get("reason") not in {
        "not-connected",
        "revoked",
        "expired",
        "owner-epoch-changed",
    }:
        return {"state": "unavailable", "reason": "Saved Canvas authorization could not be verified."}
    return {"state": "disconnected", "reason": "No usable saved Canvas read authorization."}


def _independent_connection(session, spec):
    manager = getattr(session.pilot, spec.runtime + "_manager", None)
    if manager is None or session.crew_profile:
        return None
    capabilities = getattr(session.pilot, spec.runtime + "_capabilities", {})
    try:
        status = manager.status(session.account_id)
    except (ProviderError, OSError, sqlite3.Error):
        status = {"connected": False, "reason": "unavailable"}
    unavailable = status.get("connected") is not True and status.get("reason") not in {
        "not-connected",
        "revoked",
        "expired",
        "owner-epoch-changed",
    }
    connected = status.get("connected") is True and session.store.read_connection_current(
        spec.namespace, session.account_id, status.get("revision"), status.get("epoch")
    )
    scopes = set(status.get("scopes", [])) if connected else set()
    operations = sorted(
        name
        for name, contract in capabilities.items()
        if set(contract.get("scopes", [])) <= scopes and connected
    )
    apps = {
        app: (
            "unavailable"
            if unavailable
            else "connected"
            if any(name.startswith(app + ".") for name in operations)
            else "disconnected"
        )
        for app, _ in spec.apps
        if any(name.startswith(app + ".") for name in capabilities)
    }
    return {
        "state": "unavailable" if unavailable else "connected" if operations else "disconnected",
        "reason": (
            f"Saved {spec.label} authorization could not be verified."
            if unavailable
            else f"Saved {spec.label} read authorization; provider reachability was not checked."
            if operations
            else f"No usable saved {spec.label} read authorization."
        ),
        "apps": apps,
        "operations": operations,
    }


def _workspace_connection(session):
    return _independent_connection(session, WORKSPACE)


def _context_generation(db, account_id):
    row = db.execute("SELECT generation FROM company_state WHERE account_id=?", (account_id,)).fetchone()
    return row[0] if row else 0


def snapshot(session, *, external_execution=False):
    """Return bounded, context-scoped metadata for the authenticated browser.

    The evidence is local journal state, not a new check of Google or carrier
    availability. Action arguments and personal content intentionally stay out
    of this general status projection.
    """
    try:
        offline = getattr(session, "owner_offline", False) is True
        with session.store.read_db(timeout=0.05) as db:
            if session._active_session(db) is None:
                return None
            account_row = db.execute(
                "SELECT id,timezone,enabled,provisioned,epoch,preferences,sms_provider "
                "FROM accounts WHERE id=? AND epoch=? AND enabled=1",
                (session.account_id, session.epoch),
            ).fetchone()
            if account_row is None:
                return None
            account = dict(account_row)
            context_generation = _context_generation(db, session.account_id)
            company_scope = db.execute(
                "SELECT enabled,muted FROM company_state WHERE account_id=?", (session.account_id,)
            ).fetchone()
            normal_scope = not company_scope or not (company_scope["enabled"] or company_scope["muted"])
            preferences = json.loads(account["preferences"])
            communication = validate_communication(preferences.get("communication", {}))
            voice = {key: val for key, val in communication["voice"].items() if key != "pronunciations"}
            publication = session.store.google_connection_change(session.account_id, _db=db)
            # Link each task to the authenticated user's original turn. Do not
            # project orphaned or former-company tasks into the current space.
            rows = db.execute(
                "SELECT t.id,t.state,t.stage,t.created,json_extract(t.args,'$.name') AS operation,"
                "json_type(t.args,'$.local_review')='object' AS local_review,"
                "l.event_id,COALESCE((SELECT MAX(a.created) FROM activity a "
                "WHERE a.account_id=t.account_id AND a.task_id=t.id),t.created) AS updated "
                "FROM tasks t JOIN owner_action_links l "
                "ON l.account_id=t.account_id AND l.action_id=t.id "
                "WHERE t.account_id=? AND t.epoch=? AND t.kind='action' "
                "AND (?=0 OR (json_extract(t.args,'$.name')='reminder.create' AND json_extract(t.args,'$.local_review.session_id')=?)) "
                "ORDER BY updated DESC,t.created DESC LIMIT 100",
                (session.account_id, session.epoch, int(offline), session.id),
            ).fetchall()
            tasks, seen = [], set()
            for row in rows:
                if (
                    row["id"] in seen
                    or blocked(db, session.account_id, row["id"])
                    or not current_db(db, session.account_id, row["event_id"])
                ):
                    continue
                operation = row["operation"]
                if not isinstance(operation, str) or not _OPERATION.fullmatch(operation):
                    continue
                seen.add(row["id"])
                tasks.append(
                    {
                        "id": row["id"],
                        "operation": operation,
                        "state": row["state"],
                        "stage": row["stage"],
                        "created_at": utc(row["created"]),
                        "updated_at": utc(row["updated"]),
                        "approval_required": row["state"] == "proposed",
                        "details_available": bool(external_execution and row["local_review"]),
                    }
                )
                if len(tasks) == _TASK_LIMIT:
                    break
        kind = "local" if session.crew_profile else account["sms_provider"]
        visibility = (
            "offline"
            if offline
            else "private"
            if session.crew_profile or not normal_scope
            else "unavailable"
            if getattr(session, "_carrier_live", None) is not None
            else "normal"
        )
        connection_info = (
            _connection(session, account, publication)
            if visibility in {"normal", "offline"} or session.crew_profile
            else {
                "state": "unavailable",
                "reason": "Connection status is hidden in this context.",
            }
        )
        read_statuses = {
            spec.namespace: (
                (_canvas_connection(session) if spec == CANVAS else _independent_connection(session, spec))
                if visibility == "normal"
                else None
            )
            for spec in READ_PROVIDERS
        }
        removable = []
        if (
            external_execution
            and getattr(session, "local_review_enabled", False)
            and normal_scope
            and not session.crew_profile
            and not getattr(session, "owner_offline", False)
            and getattr(session, "_carrier_live", None) is None
        ):
            removable = [
                {"namespace": spec.namespace, "label": spec.label}
                for spec in READ_PROVIDERS
                if (read_statuses.get(spec.namespace) or {}).get("state") == "connected"
                and getattr(session.pilot, spec.runtime + "_manager", None) is not None
            ]
        from .studio_tasks_create import grant_current as tasks_create_grant_current

        create_connected = bool(
            external_execution
            and visibility == "normal"
            and getattr(session, "local_review_enabled", False)
            and not getattr(session, "owner_offline", False)
            and tasks_create_grant_current(session.pilot, session.account_id) is not None
        )
        from .studio_todo_create import grant_current as todo_create_grant_current

        todo_connected = bool(
            external_execution
            and visibility == "normal"
            and getattr(session, "local_review_enabled", False)
            and not getattr(session, "owner_offline", False)
            and todo_create_grant_current(session.pilot, session.account_id) is not None
        )
        from .studio_calendar_entry import available as calendar_entry_available

        calendar_entry_connected = bool(
            external_execution and visibility == "normal" and calendar_entry_available(session)
        )
        for task in tasks:
            operation = task["operation"]
            if operation=="calendar.cancel":
                from .studio_calendar_cancel import grant_ready

                task["details_available"]=bool(task["details_available"] and external_execution and visibility=="normal" and grant_ready(session.pilot,session.account_id))
                continue
            if operation == "microsoft.todo.task.create":
                task["details_available"] = bool(task["details_available"] and todo_connected)
                continue
            if operation == "tasks.task.create":
                task["details_available"] = bool(task["details_available"] and create_connected)
                continue
            read_spec = read_target(operation)
            provider_info = read_statuses.get(read_spec.namespace) if read_spec else connection_info
            if (
                operation == "reminder.create"
                or provider_info is None
                or provider_info["state"] != "connected"
                or ("operations" in provider_info and operation not in provider_info["operations"])
            ):
                task["details_available"] = False
        if external_execution and visibility == "normal":
            from .studio_tasks_reschedule import activities as correction_activities

            from .studio_tasks_completion import activities as completion_activities

            extra = correction_activities(session, context_generation) + completion_activities(session, context_generation)
            if extra:
                merged = {task["id"]: task for task in tasks}
                merged.update({task["id"]: task for task in extra})
                tasks = sorted(
                    merged.values(), key=lambda task: (task["updated_at"], task["created_at"]), reverse=True
                )[:_TASK_LIMIT]
        # A local owner lab may read an existing route mapping, but no handset
        # delivery is implied and it may not have an available channel adapter.
        from .studio_channel_wording import projection as _wording_channels

        status = {
            "protocol": PROTOCOL,
            "context_generation": context_generation,
            "scope": context_generation,
            "account_kind": "local" if session.crew_profile else "owner",
            **({"offline": True} if offline else {}),
            "enabled": bool(account["enabled"]),
            "provisioned": bool(account["provisioned"]),
            "time_zone": account["timezone"],
            "wording_profile": effective_profile(preferences, "voice"),
            **(
                {"wording_channels": _wording_channels(communication, context_generation)}
                if normal_scope and not session.crew_profile
                else {}
            ),
            "voice": voice,
            "google": connection_info,
            "google_chat_setup_available": bool(
                visibility == "normal"
                and account["provisioned"]
                and getattr(session, "local_review_enabled", False)
                and connection_info.get("state") == "disconnected"
                and callable(getattr(session.pilot, "google_chat_consent", None))
            ),
            **{
                spec.runtime: read_statuses[spec.namespace]
                for spec in READ_PROVIDERS
                if read_statuses[spec.namespace] is not None
            },
            "removable_read_connections": removable,
            "connection_directory": project_connections(
                connection_info,
                read_statuses,
                removable,
                visibility=visibility,
                guided_setup=bool(
                    visibility == "normal"
                    and external_execution
                    and getattr(session, "local_review_enabled", False)
                ),
            ),
            "channel": {
                "kind": kind,
                "bound": bool(account["provisioned"]) and not session.crew_profile,
                "available": not session.crew_profile and session.pilot.sms_adapter is not None,
            },
            "tasks": tasks,
            "tasks_create_available": create_connected,
            "todo_create_available": todo_connected,
            "lead_queue_available": visibility == "normal",
            "briefing_controls_available": visibility == "normal",
            "calendar_entry_available": calendar_entry_connected,
            "external_execution": bool(
                external_execution
                and not offline
                and not session.crew_profile
                and (
                    connection_info["state"] == "connected"
                    or create_connected
                    or todo_connected
                    or any(
                        info is not None and info["state"] == "connected" for info in read_statuses.values()
                    )
                )
            ),
        }
        # The token store is separate from SQLite. Recheck the live session
        # after reading it, so a concurrent epoch change cannot return old data.
        with session.store.read_db(timeout=0.05) as db:
            if (
                session._active_session(db) is None
                or _context_generation(db, session.account_id) != context_generation
            ):
                return None
            from .studio_conversation_lanes import badge
            from .studio_owner_role import prior_session_wait_seconds
            from .studio_quiet_hours import projection as quiet_projection, checkin_projection

            status["lane_badge"] = badge(session, db, context_generation)
            status["prior_session_wait_seconds"] = prior_session_wait_seconds(db, session, session.store.clock())
            if not session.crew_profile:
                current_prefs = db.execute(
                    "SELECT preferences,timezone FROM accounts WHERE id=? AND epoch=? AND enabled=1",
                    (session.account_id, session.epoch),
                ).fetchone()
                if current_prefs is not None:
                    prefs = json.loads(current_prefs["preferences"])
                    now = session.store.clock()
                    current_company = db.execute(
                        "SELECT enabled,muted FROM company_state WHERE account_id=?", (session.account_id,)
                    ).fetchone()
                    if not current_company or not (current_company["enabled"] or current_company["muted"]):
                        status["quiet_hours"] = quiet_projection(prefs, current_prefs["timezone"], context_generation, now)
                    else:
                        status["checkin_schedule"] = checkin_projection(session, db, context_generation, prefs, now)
        return status
    except (ProviderError, sqlite3.Error, ValueError, KeyError, OSError):
        return None
