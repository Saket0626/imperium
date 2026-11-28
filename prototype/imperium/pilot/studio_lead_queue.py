"""Bounded explicit owner-local lead journal inspection. No workflow writes.

Only owner-entered lead metadata is projected. Gmail imports, contact fields,
action payloads, approval authority and provider receipts never leave this view.
"""

from __future__ import annotations

import json
import math
import re
import sqlite3

from .contracts import ProviderError
from .leads import _config, _instant
from .privacy import _table, blocked
from .store import _action_digest, encode, identity, utc

VERSION = "studio-lead-queue-v1"
MAX_WORKFLOWS = 8
MAX_LEADS = 20
_WORKFLOW_ID = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")
_ID = re.compile(r"[a-f0-9]{32}\Z")
_QUALIFICATION = {"qualified", "needs_information", "disqualified"}
_LEAD_STAGES = _QUALIFICATION | {
    "followup_proposed",
    "followup_verified",
    "meeting_proposed",
    "meeting_verified",
}
_TASK_STATES = {
    "proposed",
    "waiting",
    "running",
    "verified",
    "failed",
    "uncertain",
    "cancelled",
    "submitted",
    "accepted",
    "delivered",
}
_TASK_STAGE = {"ready", "issuing"}
_FIELDS = {"name", "email", "company", "service", "need", "estimated_value", "currency", "subject"}


def _valid_time(value, now, *, future=False):
    return (
        type(value) in (int, float)
        and math.isfinite(value)
        and 0 <= value <= now + (366 * 86400 if future else 5)
    )


def _current(session, scope, db):
    if (
        session.crew_profile
        or getattr(session, "owner_offline", False)
        or getattr(session, "_carrier_live", None) is not None
        or session._active_session(db) is None
    ):
        return False
    account = db.execute(
        "SELECT epoch,enabled,provisioned,sms_provider FROM accounts WHERE id=?", (session.account_id,)
    ).fetchone()
    if (
        not account
        or account["epoch"] != session.epoch
        or not account["enabled"]
        or not account["provisioned"]
        or account["sms_provider"] == "local"
    ):
        return False
    state = db.execute(
        "SELECT generation,enabled,muted FROM company_state WHERE account_id=?", (session.account_id,)
    ).fetchone()
    return (state["generation"] if state else 0) == scope and not (
        state and (state["enabled"] or state["muted"])
    )


def _workflow(row, now):
    if (
        type(row["id"]) is not str
        or not _WORKFLOW_ID.fullmatch(row["id"])
        or type(row["revision"]) is not int
        or row["revision"] <= 0
    ):
        return None
    try:
        config = _config(json.loads(row["config"]))
    except (ProviderError, TypeError, ValueError, KeyError):
        return None
    if config["workflow_id"] != row["id"] or encode(config) != row["config"]:
        return None
    expiry = config.get("expires_at")
    expired = expiry is not None and expiry <= now
    state = "disabled" if not config["enabled"] else "expired" if expired else "enabled"
    return {
        "workflow_id": row["id"],
        "revision": row["revision"],
        "state": state,
        "owner_intake_enabled": state == "enabled" and "owner" in config["allowed_sources"],
    }


def _owner_evidence(value, event, now):
    try:
        if type(value) is not dict or set(value) != {
            "provider",
            "operation",
            "external_id",
            "retrieved_at",
            "data",
            "verified",
        }:
            return False
        return (
            value["provider"] == "owner"
            and value["operation"] == "lead.intake"
            and value["external_id"] == event
            and value["verified"] is True
            and type(value["data"]) is dict
            and _valid_time(_instant(value["retrieved_at"]), now)
        )
    except (ProviderError, TypeError, ValueError, KeyError):
        return False


def _action(db, session, lead, revision, now):
    # Do not read provider receipts or project payloads. A matching local link
    # proves only the local broker state, not delivery or present authority.
    row = db.execute(
        "SELECT a.task_id,a.request_id,a.revision,a.kind AS lead_kind,a.action,a.due AS original_due,a.created AS link_created,"
        "t.args,t.state,t.stage,t.action_digest,t.created AS task_created "
        "FROM lead_actions a JOIN tasks t ON t.id=a.task_id AND t.account_id=a.account_id "
        "WHERE a.account_id=? AND a.workflow_id=? AND a.lead_id=? AND t.epoch=? AND t.kind='action' "
        "ORDER BY a.created DESC,a.task_id DESC LIMIT 1",
        (session.account_id, lead["workflow_id"], lead["id"], session.epoch),
    ).fetchone()
    if row is None:
        return None
    try:
        if type(row["task_id"]) is str and blocked(db, session.account_id, row["task_id"]):
            return None
        if (
            type(row["task_id"]) is not str
            or not _ID.fullmatch(row["task_id"])
            or row["lead_kind"] not in {"followup", "meeting"}
            or row["state"] not in _TASK_STATES
            or row["stage"] not in _TASK_STAGE
            or type(row["revision"]) is not int
            or row["revision"] <= 0
            or type(row["request_id"]) is not str
            or not _WORKFLOW_ID.fullmatch(row["request_id"])
            or not _valid_time(row["original_due"], now, future=True)
            or not _valid_time(row["link_created"], now)
            or not _valid_time(row["task_created"], now)
            or row["link_created"] > row["task_created"] + 5
        ):
            return {"state": "unavailable"}
        action, args = json.loads(row["action"]), json.loads(row["args"])
        if (
            type(action) is not dict
            or set(action) != {"name", "arguments"}
            or type(action["arguments"]) is not dict
            or type(args) is not dict
        ):
            return {"state": "unavailable"}
        expected = {
            "workflow_id": lead["workflow_id"],
            "lead_id": lead["id"],
            "config_revision": row["revision"],
            "request_id": row["request_id"],
        }
        allowed = (
            {"gmail.send", "gmail.reply"}
            if row["lead_kind"] == "followup"
            else {"calendar.create", "calendar.update"}
        )
        if (
            action["name"] not in allowed
            or {key: args.get(key) for key in ("name", "arguments")} != action
            or args.get("lead_workflow") != expected
            or row["action_digest"] != _action_digest(session.account_id, row["task_id"], args)
        ):
            return {"state": "unavailable"}
        return {
            "kind": row["lead_kind"],
            "task_label": "…" + row["task_id"][-6:],
            "state": row["state"],
            "phase": row["stage"],
            "original_due_at": utc(row["original_due"]),
            "current_workflow_revision": row["revision"] == revision,
        }
    except (AttributeError, TypeError, ValueError, KeyError, OverflowError, OSError):
        return {"state": "unavailable"}


def _lead(db, session, row, workflows, now, actions_available):
    try:
        event = row["source_event"]
        if (
            row["workflow_id"] not in workflows
            or row["source"] != "owner"
            or type(row["id"]) is not str
            or not _ID.fullmatch(row["id"])
            or type(event) is not str
            or not 1 <= len(event) <= 128
            or row["id"] != identity("lead", session.account_id, row["workflow_id"], "owner", event)
            or blocked(db, session.account_id, row["id"])
            or blocked(db, session.account_id, event)
            or row["stage"] not in _LEAD_STAGES
            or not _valid_time(row["created"], now)
            or not _valid_time(row["updated"], now)
            or row["updated"] < row["created"]
        ):
            return None
        fields = json.loads(row["fields"])
        proof = json.loads(row["evidence"])
        latest = json.loads(row["latest_evidence"])
        qualification = json.loads(row["qualification"])
        if (
            type(fields) is not dict
            or set(fields) - _FIELDS
            or any(type(value) is not str for value in fields.values())
            or row["digest"] != identity("owner", event, fields)
            or not _owner_evidence(proof, event, now)
            or not _owner_evidence(latest, event, now)
            or type(qualification) is not dict
            or qualification.get("status") not in _QUALIFICATION
            or qualification.get("automatic_rule_evaluation") is not True
        ):
            return None
        projection = {
            "workflow_id": row["workflow_id"],
            "lead_label": "…" + row["id"][-6:],
            "saved_qualification": qualification["status"],
            "saved_stage": row["stage"],
            "updated_at": utc(row["updated"]),
            "linked_action": None,
        }
        projection["linked_action"] = (
            _action(db, session, row, workflows[row["workflow_id"]]["revision"], now)
            if actions_available
            else None
        )
        return projection
    except (ProviderError, AttributeError, TypeError, ValueError, KeyError, OverflowError, OSError):
        return None


def project(session, scope, generation):
    """One bounded local SQLite snapshot, scoped to active normal Studio."""
    if type(scope) is not int or scope < 0 or type(generation) is not int or generation < 0:
        return None
    try:
        with session.lock:
            if session.generation != generation or session.busy or session.listening_context is not None:
                return None
            with session.store.read_db(timeout=0.05) as db:
                if not _current(session, scope, db):
                    return None
                now = session.store.clock()
                workflow_rows = (
                    db.execute(
                        "SELECT id,revision,config FROM lead_workflows WHERE account_id=? ORDER BY id LIMIT ?",
                        (session.account_id, MAX_WORKFLOWS + 1),
                    ).fetchall()
                    if _table(db, "lead_workflows")
                    else []
                )
                workflows = {}
                for row in workflow_rows[:MAX_WORKFLOWS]:
                    if item := _workflow(row, now):
                        workflows[item["workflow_id"]] = item
                records = (
                    db.execute(
                        "SELECT id,workflow_id,source,source_event,digest,fields,evidence,latest_evidence,qualification,stage,created,updated "
                        "FROM lead_records r WHERE account_id=? AND source='owner' AND workflow_id IN (SELECT value FROM json_each(?)) "
                        "AND NOT EXISTS(SELECT 1 FROM privacy_items p WHERE p.account_id=r.account_id AND p.item_id IN (r.id,r.source_event)) "
                        "ORDER BY updated DESC,id DESC LIMIT ?",
                        (session.account_id, encode(list(workflows)), MAX_LEADS + 1),
                    ).fetchall()
                    if workflows and _table(db, "lead_records")
                    else []
                )
                actions_available = _table(db, "lead_actions")
                leads = []
                # Import lazily; lifecycle validates the existing closed row
                # projection and never expands ordinary queue contact data.
                from .studio_lead_lifecycle import _eligible as lifecycle_eligible
                from .studio_lead_followup import eligible_recipient

                configurations = {
                    row["id"]: _config(json.loads(row["config"]))
                    for row in workflow_rows
                    if row["id"] in workflows
                }

                for row in records[:MAX_LEADS]:
                    if item := _lead(db, session, row, workflows, now, actions_available):
                        item["manageable"] = bool(
                            getattr(session, "local_review_enabled", False)
                            and item["linked_action"] is None
                            and lifecycle_eligible(db, session, row, workflows, now)
                        )
                        item["followup_eligible"] = bool(
                            item["manageable"]
                            and eligible_recipient(row, configurations[row["workflow_id"]], now)
                        )
                        leads.append(item)
                result = {
                    "version": VERSION,
                    "scope": scope,
                    "generation": generation,
                    "captured_at": utc(now),
                    "workflows": list(workflows.values()),
                    "leads": leads,
                    "coverage": {
                        "scope": "owner-entered-local-journal",
                        "workflow_candidates": min(len(workflow_rows), MAX_WORKFLOWS),
                        "lead_candidates": min(len(records), MAX_LEADS),
                        "omitted_workflows": min(len(workflow_rows), MAX_WORKFLOWS) - len(workflows),
                        "omitted_leads": min(len(records), MAX_LEADS) - len(leads),
                        "more_workflows": len(workflow_rows) > MAX_WORKFLOWS,
                        "more_leads": len(records) > MAX_LEADS,
                    },
                }
            # Recheck live binding after materialization, including another
            # account/session epoch or Company change during SQLite read.
            with session.store.read_db(timeout=0.05) as db:
                if (
                    session.generation != generation
                    or session.busy
                    or session.listening_context is not None
                    or not _current(session, scope, db)
                ):
                    return None
            return result
    except (ProviderError, OSError, sqlite3.Error, AttributeError, ValueError, TypeError, OverflowError):
        return None
