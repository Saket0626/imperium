"""Exact, bounded first-value Gmail inbox review for normal owner Studio.

This is an explicit UI command, not a general-language classifier or an
inference of permission. The existing review and connector perform the
provider read; no headers are fetched here.
"""

from datetime import datetime
import json
import re
import sqlite3
import time

from .contracts import ProviderError
from .google import GMAIL_READ


COMMAND = "Review up to five unread Gmail messages"
OPERATION = "gmail.search"
READ_PREFIX = "Review selected Gmail message "
_ID = re.compile(r"[a-f0-9]{32}\Z")
_DIGEST = re.compile(r"[a-f0-9]{64}\Z")
_MESSAGE = re.compile(r"[A-Za-z0-9_-]{1,64}\Z")
FRESH_SECONDS = 900


# Only explicit, standalone header-check intent. Requests for content,
# importance, sender/date filters, or mixed work remain generative.
_NATURAL = re.compile(
    r"(?:please +)?(?:(?:can|could|would) you +)?"
    r"(?:check|show|list) +(?:me +)?(?:my +|the +)?(?:up to five +)?unread +"
    r"(?:gmail(?: messages?| emails?)?|emails?|mail|inbox messages?)(?: +please)?[.!?]*",
    re.IGNORECASE | re.ASCII,
)


def natural_request(text):
    return (
        isinstance(text, str)
        and len(text) <= 120
        and "\n" not in text
        and "\r" not in text
        and _NATURAL.fullmatch(text.strip()) is not None
    )


def recognizes(text):
    return isinstance(text, str) and (text.strip() == COMMAND or natural_request(text))


def needs_connection(session):
    """Missing read scope or genuinely absent grant; not a failed verification."""
    tokens = session.pilot.local_token_store
    if tokens is None:
        return False
    try:
        status = tokens.status(session.account_id, timeout=0.05)
        if status.get("connected") is True:
            return GMAIL_READ not in status.get("scopes", ())
        return status.get("reason") == "google-not-connected"
    except (ProviderError, OSError, sqlite3.Error, ValueError):
        return False


def selected_request(text):
    return isinstance(text, str) and (text == READ_PREFIX.rstrip() or text.startswith(READ_PREFIX))


def search_choices(session, db, task):
    """Project only current verified exact first-value search headers."""
    from .studio_calendar_entry import source_row
    from .studio_tasks_create import _normal_scope

    try:
        owner, now = session.account_id, session.store.clock()
        if (
            not _normal_scope(session, db, session.context_generation(db))
            or session.store.google_connection_change(owner, _db=db) is not None
            or not grant_available(session, session.pilot.local_token_store.status(owner, timeout=0.05))
            or task["state"] != "verified"
            or task["error"] is not None
            or task["args"]["name"] != OPERATION
            or task["args"]["arguments"] != {"query": "in:inbox is:unread", "max_results": 5}
        ):
            return None
        marker = task["args"]["local_review"]
        source = source_row(db, owner, marker["event_id"])
        if source is None or source["session_id"] != session.id or not recognizes(source["content"]):
            return None
        result = task["result"]
        data = result["data"]
        stamp = datetime.fromisoformat(result["retrieved_at"].replace("Z", "+00:00"))
        if (
            result["provider"] != "google"
            or result["operation"] != OPERATION
            or result["verified"] is not True
            or stamp.tzinfo is None
            or not 0 <= (datetime.fromtimestamp(now, stamp.tzinfo) - stamp).total_seconds() <= FRESH_SECONDS
            or data["query"] != "in:inbox is:unread"
            or data["bodies_retrieved"] is not False
            or type(data["messages"]) is not list
            or len(data["messages"]) > 5
        ):
            return None
        choices = []
        seen = set()
        for row in data["messages"]:
            mid = row["id"]
            if (
                type(mid) is not str
                or not _MESSAGE.fullmatch(mid)
                or mid in seen
                or type(row["headers"]) is not list
            ):
                return None
            seen.add(mid)
            headers = {}
            for item in row["headers"]:
                if type(item.get("name")) is str and type(item.get("value")) is str:
                    headers.setdefault(item["name"].casefold(), item["value"])
            choices.append(
                {
                    "id": mid,
                    "subject": headers.get("subject", "")[:200],
                    "sender": headers.get("from", "")[:200],
                }
            )
        return {"source_id": task["id"], "digest": task["action_digest"], "choices": choices}
    except (
        ProviderError,
        OSError,
        sqlite3.Error,
        KeyError,
        TypeError,
        ValueError,
        AttributeError,
        OverflowError,
    ):
        return None


def respond_selected(session, account, text, event_id, current, *, timings=None):
    """Verify the selected receipt again, then use the existing exact read review."""
    from .google import _unique_json_object, _reject_json_constant
    from .local_review import _row
    from .studio_calendar_entry import source_row
    from .voice_conversation import _propose_review

    fail = "That inbox result is no longer available. Run a fresh unread-mail check. No message was read."
    if session is None or session.account_id != account["id"] or not selected_request(text):
        return fail, None
    try:
        form = json.loads(
            text[len(READ_PREFIX) :],
            object_pairs_hook=_unique_json_object,
            parse_constant=_reject_json_constant,
        )
        if type(form) is not dict or set(form) != {"source_id", "digest", "message_id"}:
            return fail, None
        if not all(
            type(form[k]) is str and p.fullmatch(form[k])
            for k, p in (("source_id", _ID), ("digest", _DIGEST), ("message_id", _MESSAGE))
        ):
            return fail, None
        if text != READ_PREFIX + json.dumps(
            {k: form[k] for k in ("source_id", "digest", "message_id")}, separators=(",", ":")
        ):
            return fail, None
    except (ValueError, TypeError, ProviderError):
        return fail, None

    def eligible():
        try:
            if not current():
                return False
            with session.store.read_db(timeout=0.05) as db:
                row = source_row(db, session.account_id, event_id)
                task = _row(session, db, form["source_id"], require_turn=False)
                view = search_choices(session, db, task) if task is not None else None
                return bool(
                    row is not None
                    and row["session_id"] == session.id
                    and row["content"] == text
                    and view is not None
                    and view["digest"] == form["digest"]
                    and any(item["id"] == form["message_id"] for item in view["choices"])
                )
        except (ProviderError, OSError, sqlite3.Error, ValueError):
            return False

    if not eligible():
        return fail, None
    start = time.monotonic()
    action, route = _propose_review(
        session.pilot,
        account,
        event_id,
        "gmail.read",
        {"message_id": form["message_id"]},
        current=eligible,
        local_review=True,
    )
    if timings is not None:
        timings.update(
            model_ms=0.0,
            proposal_ms=(time.monotonic() - start) * 1000,
            planning_path="exact-owner-inbox-message-review",
            tool_state="not-dispatched",
        )
    if not action or route != "LOCAL":
        return fail, None
    return "Review the selected message before I read its content.", action


def grant_available(session, status):
    """Describe a local saved grant, not provider reachability."""
    return bool(
        session is not None
        and getattr(session, "local_review_enabled", False)
        and not session.crew_profile
        and not getattr(session, "owner_offline", False)
        and getattr(session, "_carrier_live", None) is None
        and OPERATION in session.pilot.capabilities
        and status.get("connected") is True
        and GMAIL_READ in status.get("scopes", ())
    )


def respond(session, account, text, event_id, current, *, timings=None):
    from .studio_calendar_entry import source_row
    from .studio_tasks_create import _normal_scope
    from .voice_conversation import _propose_review

    unavailable = (
        "This inbox review needs your connected Gmail read permission in normal Studio. No email was read."
    )
    if session is None or not recognizes(text) or session.account_id != account["id"]:
        return unavailable, None
    owner, store, pilot = session.account_id, session.store, session.pilot
    tokens = pilot.local_token_store
    if tokens is None:
        return unavailable, None

    def eligible(scope):
        try:
            if not current() or not grant_available(session, tokens.status(owner, timeout=0.05)):
                return False
            with store.read_db(timeout=0.05) as db:
                row = source_row(db, owner, event_id)
                return bool(
                    _normal_scope(session, db, scope)
                    and store.google_connection_change(owner, _db=db) is None
                    and row is not None
                    and row["session_id"] == session.id
                    and row["content"] == text
                )
        except (ProviderError, OSError, sqlite3.Error, ValueError):
            return False

    scope = session.context_generation()
    if not eligible(scope):
        return unavailable, None
    start = time.monotonic()
    action, route = _propose_review(
        pilot,
        account,
        event_id,
        OPERATION,
        {"query": "in:inbox is:unread", "max_results": 5},
        current=lambda: eligible(scope),
        local_review=True,
    )
    if timings is not None:
        timings.update(
            model_ms=0.0,
            proposal_ms=(time.monotonic() - start) * 1000,
            planning_path="exact-owner-unread-inbox-review",
            tool_state="not-dispatched",
        )
    if route != "LOCAL" or not action:
        return "The inbox review is no longer current. No email was read.", None
    return (
        "Review this check of up to five unread inbox messages. I'll retrieve headers only after you approve.",
        action,
    )
