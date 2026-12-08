"""Read-only, owner/context-bound task status; model text never supplies evidence."""

from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
import re
import time

from . import calendar_open_times
from .contacts import current as contact_current
from .google import CAPABILITIES as GOOGLE_CAPABILITIES
from .profiles import effective_profile, render_event, validate_communication
from .policy import schedule_status
from .provider_time import fresh_provider_time, parse_provider_time
from .receipts import render_receipt
from .read_providers import READ_OPERATIONS
from .store import (
    ACTION_EXPIRED_BEFORE_DISPATCH,
    GOOGLE_RECHECK_TTL,
    REVIEW_CONTACT_STALE,
    Store,
    _action_digest,
    encode,
    review_delivery_parts,
    utc,
)
from .contracts import ProviderError


VERSION = "vance-work-status-v10"
UNCONFIRMED_WRITE_DETAIL = (
    "An attempt may have reached the provider. Check the activity and reconcile before retrying."
)
_EXPLICIT = re.compile(
    r"(?:(?:work )?status|what(?: is|'s|’s) the status of)\s+([a-f0-9]{32})", re.IGNORECASE
)
_RECHECK = re.compile(r"(?:recheck|check again)\s+([a-f0-9]{32})", re.IGNORECASE)
_RECHECK_FOLLOWUP = re.compile(
    r"(?:(?:can|could|would)\s+you\s+|please\s+)?"
    r"(?:recheck\s+(?:google|gmail)|check\s+(?:google|gmail)\s+again)(?:,?\s+please)?",
    re.IGNORECASE,
)
_GOOGLE_WRITES = {name for name, capability in GOOGLE_CAPABILITIES.items() if capability["mutation"]}
_RECENT_WORK_SECONDS = 900
_FOLLOWUP = re.compile(r"(?:any update(?: on that)?|is (?:it|that) done|did (?:it|that) go through)", re.I)
HOME_STATUS = re.compile(r"home status\s+([a-f0-9]{32})", re.IGNORECASE)
_HOME_RECHECK = re.compile(r"home recheck\s+([a-f0-9]{32})", re.IGNORECASE)
_OWNER_ID = re.compile(r"(?<![A-Za-z0-9])[a-fA-F0-9]{32}(?![A-Za-z0-9])")
_HOME_ADDRESS = re.compile(
    r"(?<![\w.!#$%&'*+/=?^_\x60{|}~@-])"
    r"[A-Za-z0-9.!#$%&'*+/=?^_\x60{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}"
    r"(?![\w@-]|\.[\w-])"
)
_SUBJECT_LABEL = r"\b(?:subject(?:\s+line)?|titled|entitled|called|named)\b"
_HOME_NOUN = r"(?:draft|email|message|note|letter)"
_HOME_SUBJECT = re.compile(
    r"(?:" + _SUBJECT_LABEL + r"|\b" + _HOME_NOUN + r"\b)"
    r"""\s*:?\s*(?:"([^"\r\n]+)"|“([^”\r\n]+)”|'([^'\r\n]+)'|‘([^’\r\n]+)’)""",
    re.IGNORECASE,
)
_HOME_RECIPIENT = re.compile(
    r"\b(?:(?:" + _HOME_NOUN + r"|the one)(?:\s+home)?(?:\s+[a-f0-9]{32})?\s+(?:to|for|reach)|"
    r"(?:sent|addressed)\s+to)\b",
    re.IGNORECASE,
)
_HOME_RECEIVER = re.compile(
    r"\b(?:did|has|have)\s+([^.!?,]{1,80}?)\s+(?:get|receive|got|received)\s+"
    r"(?:my|the|that|this)\s+(?:home\s+)?" + _HOME_NOUN + r"\b",
    re.IGNORECASE,
)
_AMBIGUOUS = "Which task do you mean? Give me one task ID from activity."
UNAVAILABLE = "That work isn't available in this context. Check the task ID in activity."
HOME_UNAVAILABLE = "That home draft isn't available in this context."
HOME_STATUS_TOOL = "company.home_status"
LATEST_BRIEFING_TOOL = "briefing.latest"
BRIEFING_SCHEDULE_TARGET = "briefing-schedule-current"
PENDING_REVIEWS_TARGET = "pending-reviews-current"
_BRIEFING_NOUN = r"(?:(?:my|the) )?(?:(?:daily|morning) )?briefing"
_BRIEFING_SCHEDULE_QUESTION = re.compile(
    r"(?:(?:at )?what time|when) (?:is|does|will) "
    + _BRIEFING_NOUN
    + r"(?: (?:scheduled(?: for)?|run|start|arrive|come))?"
    + r"|is "
    + _BRIEFING_NOUN
    + r" (?:scheduled|active|on)"
    + r"|(?:what is|what's) "
    + _BRIEFING_NOUN
    + r" schedule"
    + r"|do i have (?:a |an active )?(?:(?:daily|morning) )?briefing schedule"
)
_BRIEFING_UNAVAILABLE = "I couldn't verify a current saved briefing."
HOME_CAPABILITIES = {
    HOME_STATUS_TOOL: {
        "description": (
            "Read the saved status of an existing home draft in the current Company context. Use for "
            "questions about whether it was saved, reviewed, sent or delivered. The host resolves the "
            "exact draft ID, recipient address or quoted subject from the current owner message. Use empty arguments. "
            "If a person is named without their address, ask for the exact address or draft ID. "
            "Asking if you can send something now is a request to send, not a status question. "
            "There is no fresh provider check, send, review, approval or retry."
        ),
        "mutation": False,
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
    },
}
_FAMILIES = {
    "any": None,
    "mail": {"gmail.send", "gmail.reply", "gmail.search", "gmail.read"},
    "calendar": {"calendar.create", "calendar.update", "calendar.availability", "calendar.list"},
    "reminder": {"reminder.create"},
    "briefing": {"briefing.schedule"},
}
_SPOKEN_PROGRESS_TOPICS = {
    "gmail": "your email request",
    "calendar": "your Calendar request",
    "reminder": "your reminder request",
    "briefing": "your briefing request",
}
_OVERVIEW_STATES = {
    "proposed": "awaiting approval",
    "waiting": "queued",
    "running": "in progress",
    "verified": "result recorded",
    "failed": "failed",
    "cancelled": "cancelled",
    "uncertain": "unconfirmed",
}
CAPABILITIES = {
    "task.status": {
        "description": (
            "Read saved status/evidence of the owner's existing work; never execute, retry, "
            "cancel or contact a provider. Use for questions about whether earlier work happened. "
            "Copy task_id only from the current owner message, otherwise omit it. The host reads "
            "the owner's ID or resolves recent linked work. Optional family narrows the lookup. "
            "Use family 'briefing' for the active schedule or next briefing time. "
            "This is saved evidence, not a fresh inbox/calendar/delivery check."
        ),
        "mutation": False,
        "parameters": {
            "type": "object",
            "properties": {
                "task_id": {
                    "type": "string",
                    "minLength": 32,
                    "maxLength": 32,
                    "pattern": "^[a-fA-F0-9]{32}$",
                },
                "family": {"type": "string", "enum": list(_FAMILIES)},
            },
            "additionalProperties": False,
        },
    },
    LATEST_BRIEFING_TOOL: {
        "description": (
            "Read the contents and source dates of an already prepared briefing. Empty arguments. "
            "Questions about delivery time, frequency or whether a briefing is scheduled use task.status "
            "with family 'briefing'. This tool neither refreshes sources nor changes a schedule."
        ),
        "mutation": False,
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
    },
}


def _task(row):
    task = dict(row)
    for field in ("args", "result"):
        task[field] = json.loads(task[field]) if task[field] else None
    return task


def _expired_before_dispatch(task, now):
    if task["state"] == "failed" and task["error"] == ACTION_EXPIRED_BEFORE_DISPATCH:
        return True
    return task["stage"] == "ready" and (
        (task["state"] in {"proposed", "waiting"} and task["expires"] <= now)
        or (task["state"] == "failed" and task["error"] == "expired")
    )


def _held_before_dispatch(task, now):
    return (
        task["held_for_revision"]
        and task["stage"] == "ready"
        and task["state"] in {"proposed", "waiting", "running"}
        and not _expired_before_dispatch(task, now)
    )


def google_write_issuing(task):
    """The local stage allows a Google write to have reached transport."""
    if task["kind"] != "action" or task["stage"] != "issuing":
        return False
    args = task["args"]
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except ValueError:
            return False
    name = args.get("name") if isinstance(args, dict) else None
    return isinstance(name, str) and (name in _GOOGLE_WRITES or name=="calendar.cancel")


def google_write_rate_limited(task):
    if task["state"] != "failed" or task["error"] != "google-rate-limited" or not google_write_issuing(task):
        return False
    result = task["result"]
    if isinstance(result, str):
        try:
            result = json.loads(result)
        except ValueError:
            return False
    return isinstance(result, dict) and result.get("dispatch") == "rate-limited"


def _failed_google_dispatch(task):
    if not (
        task["state"] == "failed"
        and google_write_issuing(task)
        and not (task["error"] == "calendar-version-changed" and task["args"]["name"] == "calendar.update")
    ):
        return None
    result = task["result"]
    if google_write_rate_limited(task):
        return "rate-limited"
    if isinstance(result, dict) and result.get("dispatch") == "not-submitted":
        return "not dispatched"
    return "unconfirmed"


def _review_delivery(db, task, now):
    if task["sms_provider"] != "bandwidth" and "messages_binding" not in (task["args"] or {}):
        return None
    reviews = review_delivery_parts(db, task["account_id"], task["id"])
    if any(review[0] in {"failed", "undelivered", "cancelled"} for review in reviews):
        return "failed"
    if reviews and all(
        review[0] == "delivered" and (at := parse_provider_time(review[1])) is not None and at <= now
        for review in reviews
    ):
        return "delivered"
    return "unconfirmed"


def _contact_blocks_pending(db, task, now):
    return (
        task["stage"] == "ready"
        and task["state"] in {"proposed", "waiting", "running"}
        and not contact_current(db, task["account_id"], task["args"] or {}, now)
    )


def _render(db, task, account, now, channel, *, rechecked=False):
    preferences = account["preferences"]
    state, stage = task["state"], task["stage"]
    evidence = {"version": VERSION, "task_id": task["id"], "state": state, "stage": stage, "as_of": utc(now)}
    held = task["held_for_revision"]
    correction = " A correction to this request is pending." if held else ""
    unknown = (
        "The original action may have reached Google."
        if rechecked and google_write_issuing(task)
        else UNCONFIRMED_WRITE_DETAIL
    )
    if held:
        evidence["correction_pending"] = True
    if _held_before_dispatch(task, now):
        evidence["resolution"] = "held-for-correction"
        return render_event("status_correction_hold", preferences=preferences, channel=channel), evidence
    if state == "verified":
        if task["schedule_kind"] in {"reminder", "briefing"}:
            enabled = bool(task["schedule_enabled"])
            next_at = task["schedule_next_at"]
            evidence.update(schedule_enabled=enabled, schedule_next_at=utc(next_at) if enabled else None)
            reply = schedule_status(task["schedule_kind"], enabled, next_at, now, account["timezone"])
            return reply + correction, evidence
        receipt = task.get("result")
        try:
            retrieved = datetime.fromisoformat(receipt["retrieved_at"].replace("Z", "+00:00"))
            if retrieved.tzinfo is None or retrieved.timestamp() > now + 1:
                raise ValueError()
            name = task["args"]["name"]
            if name in READ_OPERATIONS and not Store.external_read_receipt_current(
                db, task["account_id"], task["epoch"], task["args"], receipt
            ):
                raise ValueError("read-admission-changed")
            spoken_calendar = channel == "voice" and name in {
                "calendar.availability",
                "calendar.list",
                "calendar.create",
                "calendar.update",
            }
            spoken_mail = channel == "voice" and name in {"gmail.send", "gmail.reply"}
            # Keep a saved slow voice setting without asking the same synth to fit
            # a three-item preview into its normal utterance budget.
            spoken_preview_limit = 3
            if spoken_calendar and name in {"calendar.availability", "calendar.list"}:
                speed = validate_communication(preferences.get("communication", {}))["voice"]["speed"]
                if speed < 0.75:
                    spoken_preview_limit = 1
            reply = render_receipt(
                name,
                receipt,
                task["args"]["arguments"],
                profile=effective_profile(preferences, channel),
                timezone=account["timezone"],
                spoken_status=spoken_calendar or spoken_mail,
                spoken_preview_limit=spoken_preview_limit,
            )
            evidence["receipt_retrieved_at"] = retrieved.astimezone(timezone.utc).isoformat()
            data = receipt.get("data")
            if (
                name == "calendar.availability"
                and type(data) is dict
                and data.get("coverage") == "selected-calendars-only"
                and "provider_window" not in data
            ):
                evidence["resolution"] = "calendar-window-unrecorded"
            if spoken_calendar:
                return reply + correction, evidence
            prefix = "" if spoken_mail else "Last saved result: "
            provider_note = "" if rechecked else " No new provider check was made."
            return prefix + reply + provider_note + correction, evidence
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
            pass
    if (
        state == "running"
        and stage == "issuing"
        and task.get("lease_until") is not None
        and now < task["lease_until"]
        and not task.get("cancellation_requested")
        and not held
    ):
        evidence["progress"] = "active-lease"
        return render_event("in_progress", preferences=preferences, channel=channel), evidence
    if state == "uncertain" or stage == "issuing" and state not in {"verified", "failed"}:
        return render_event(
            "uncertain",
            unknown + correction,
            preferences,
            channel,
        ), evidence
    if _expired_before_dispatch(task, now):
        evidence.update(resolution="expired-before-dispatch", expires_at=utc(task["expires"]))
        return render_event("status_request_expired", preferences=preferences, channel=channel), evidence
    if _contact_blocks_pending(db, task, now):
        evidence["resolution"] = REVIEW_CONTACT_STALE
        if state == "proposed" and (delivery := _review_delivery(db, task, now)) is not None:
            evidence["review_delivery"] = delivery
        return render_event(REVIEW_CONTACT_STALE, preferences=preferences, channel=channel), evidence
    if dispatch := _failed_google_dispatch(task):
        if dispatch == "rate-limited":
            evidence["resolution"] = "rate-limited"
            return render_event(
                "status_write_rate_limited", preferences=preferences, channel=channel
            ), evidence
        if dispatch == "not dispatched":
            evidence["resolution"] = "not-dispatched"
            return render_event(
                "status_write_not_submitted", preferences=preferences, channel=channel
            ), evidence
        evidence["resolution"] = "outcome-unconfirmed"
        return render_event("uncertain", unknown + correction, preferences, channel), evidence
    if state == "proposed" and stage == "ready":
        delivery = _review_delivery(db, task, now)
        if delivery is not None:
            evidence["review_delivery"] = delivery
            return render_event(
                "status_review_" + delivery, preferences=preferences, channel=channel
            ), evidence
        return render_event(
            "proposed",
            "The proposal is waiting for exact approval; it has not been dispatched.",
            preferences,
            channel,
        ), evidence
    if state in {"waiting", "running"} and stage == "ready":
        return "The task is queued or being prepared. No provider dispatch is recorded yet.", evidence
    if state == "cancelled" and stage == "ready":
        return (
            "Pending work was cancelled before dispatch. This did not undo any earlier completed action.",
            evidence,
        )
    if state == "failed":
        if task.get("error") == "calendar-version-changed" and task["args"]["name"] == "calendar.update":
            return render_event("calendar_review_stale", preferences=preferences, channel=channel), evidence
        if (
            task.get("error") == "calendar-coverage-incomplete"
            and task["args"]["name"] == "calendar.availability"
        ):
            evidence["resolution"] = "calendar-coverage-incomplete"
            return render_event(
                "calendar_coverage_incomplete", preferences=preferences, channel=channel
            ), evidence
        return render_event(
            "failed",
            "A completed effect wasn't verified. Review activity before retrying.",
            preferences,
            channel,
        ), evidence
    return render_event(
        "uncertain",
        "The saved evidence does not establish the result. Check activity before retrying." + correction,
        preferences,
        channel,
    ), evidence


def explicit_task_id(text):
    explicit = _EXPLICIT.fullmatch(text.strip().lower().rstrip(".!?").strip())
    return explicit[1] if explicit else None


def is_followup(text):
    return (
        calendar_open_times.recognizes(text)
        or _FOLLOWUP.fullmatch(text.strip().rstrip(".!?").strip()) is not None
    )


_REVIEW_QUESTION = re.compile(
    r"(?:what(?: is|'s) (?:waiting for|pending) my approval|what (?:needs|requires) my approval|"
    r"what do i (?:still )?need to approve|anything waiting for my approval|"
    r"do (?:i|you) have anything (?:to approve|waiting for (?:my )?approval)|"
    r"(?:show|list) (?:me )?my pending (?:approvals|reviews))"
)
_REVIEW_LABELS = {
    "gmail.send": "Outgoing email", "gmail.reply": "Email reply",
    "calendar.create": "New calendar event", "calendar.update": "Calendar change",
    "calendar.cancel": "Calendar cancellation", "reminder.create": "Reminder",
    "briefing.schedule": "Briefing schedule",
}


def _review_question(text):
    if not isinstance(text, str) or len(text) > 120 or not text.isprintable():
        return False
    normalized = " ".join(text.casefold().replace("’", "'").split()).rstrip(".!?")
    return _REVIEW_QUESTION.fullmatch(normalized) is not None


def is_overview(text):
    return isinstance(text, str) and (text.strip().upper() in {"HELP", "STATUS"} or _review_question(text))


def is_briefing_schedule_query(text):
    """A narrow, explicit saved-schedule read, never a setup or prior-task check."""
    if not isinstance(text, str) or len(text) > 200:
        return False
    normalized = " ".join(text.strip().casefold().replace("’", "'").rstrip(".!?").split())
    return _BRIEFING_SCHEDULE_QUESTION.fullmatch(normalized) is not None


def _overview(db, account, current, now, channel):
    evidence = {"version": VERSION, "resolution": "overview", "as_of": utc(now)}
    if current["content"].strip().upper() == "HELP":
        return (
            "You can ask me a question or request a task. STATUS shows recent work. "
            "Use APPROVE <id> for a reviewed proposal or CANCEL <id> for pending work. STOP pauses contact. "
            "LATEST BRIEFING shows your saved briefing. "
            "To save a fact, text Remember name: fact. To remove it, text Forget name.",
            evidence,
        )
    review_only = _review_question(current["content"])
    if review_only and channel == "voice":
        evidence["status_target"] = PENDING_REVIEWS_TARGET
    if current["company_context"] is not None:
        if review_only:
            return "Work reviews stay in your normal assistant conversation.", evidence
        return "For a saved home draft, text HOME STATUS followed by its draft ID.", evidence
    state_filter = "AND state='proposed' AND stage='ready' AND expires>? " if review_only else ""
    parameters = (account["id"], account["epoch"], now) if review_only else (account["id"], account["epoch"])
    candidates = db.execute(
        "SELECT id FROM tasks WHERE account_id=? AND epoch=? AND kind='action' "
        + state_filter + "ORDER BY created DESC,rowid DESC",
        parameters,
    )
    lines = []
    for row in candidates:
        task = _visible_task(db, account, row[0])
        if task is None:
            continue
        state = _OVERVIEW_STATES.get(task["state"], "unconfirmed")
        if task["stage"] == "issuing" and task["state"] not in {"failed", "verified"}:
            state = "unconfirmed"
        elif task["state"] == "verified" and task["result"] is None:
            state = "unconfirmed"
        elif _expired_before_dispatch(task, now):
            state = "expired"
        elif _held_before_dispatch(task, now):
            state = "on hold for a correction"
        elif _contact_blocks_pending(db, task, now):
            state = "on hold because the saved contact changed or expired"
        elif dispatch := _failed_google_dispatch(task):
            state = dispatch
        elif state == "awaiting approval" and (delivery := _review_delivery(db, task, now)) in {
            "failed",
            "unconfirmed",
        }:
            state = "review delivery " + delivery
        if task["held_for_revision"] and state in {"unconfirmed", "result recorded"}:
            state += " with a correction pending"
        if review_only:
            label = _REVIEW_LABELS.get(task["args"]["name"], "Task")
            reference = f" ({task['id']})" if channel == "sms" else ""
            lines.append(f"{label}{reference}, {state}.")
        else:
            lines.append(f"{task['id']} is {state}.")
        if len(lines) == 4:
            break
    if review_only:
        if not lines:
            return "I found no pending work reviews.", evidence
        if len(lines) == 1:
            return lines[0], evidence
        return "\n".join(["Your latest pending reviews, newest first.", *lines]), evidence
    if not lines:
        return "There is no recent work in this context.", evidence
    return "\n".join(["Recent saved work", *lines, "Text STATUS with a task ID for details."]), evidence


def respond(store, account, text, event_id, *, channel, followup=None, bound_target=None):
    """Resolve explicit status or one short follow-up bound at authenticated intake."""
    if is_briefing_schedule_query(text):
        with store.read_db() as db:
            current = _owner_turn(db, account, event_id)
            if current["content"].strip() != text.strip():
                raise ProviderError("work-status-source-changed")
            return _briefing_schedule_status(db, account, store.clock())
    if is_overview(text):
        with store.db() as db:
            db.execute("BEGIN")
            current = _owner_turn(db, account, event_id, include_company=True)
            return _overview(db, account, current, store.clock(), channel)
    if text.strip().rstrip(".!?").upper() == "LATEST BRIEFING":
        return resolve_briefing(store, account, {}, event_id)
    target = explicit_task_id(text)
    if target is not None:
        return resolve(store, account, {"task_id": target}, event_id, channel=channel)
    if not is_followup(text):
        return None
    if followup is None:
        if not calendar_open_times.recognizes(text):
            return None
        followup = "unavailable"
    with store.db() as db:
        db.execute("BEGIN")
        current = _owner_turn(db, account, event_id)
        if current["content"].strip() != text.strip():
            raise ProviderError("work-status-source-changed")
        now = store.clock()
        evidence = {"version": VERSION, "as_of": utc(now)}
        if followup == "selection-changed":
            return _selection_changed(now)
        if followup == "ambiguous":
            message = (
                "Which Calendar check do you mean? In Activity, find the exact task ID and say Open times for calendar check followed by that ID."
                if calendar_open_times.recognizes(text)
                else _AMBIGUOUS
            )
            return message, evidence | {"resolution": "ambiguous"}
        if followup == "unavailable":
            return (
                "I don't have a saved Calendar availability check in this context. No new check was made.",
                evidence | {"resolution": "unavailable"},
            )
        task = _visible_task(db, account, bound_target)
        if task is None:
            return UNAVAILABLE, evidence | {"resolution": "unavailable"}
        return _render_bound(db, task, account, current, now, channel)


def _owner_turn(db, account, event_id, *, include_company=False):
    from .presence import current_db

    current = db.execute(
        "SELECT m.id,m.created,m.prior_message_id,m.content,m.event_id,c.context AS company_context FROM messages m "
        "JOIN accounts a ON a.id=m.account_id "
        "LEFT JOIN company_turns c ON c.account_id=m.account_id AND c.event_id=m.event_id "
        "WHERE m.account_id=? AND m.event_id=? AND m.role='user' AND a.enabled=1 AND a.epoch=? "
        "AND (? OR c.event_id IS NULL)",
        (account["id"], event_id, account["epoch"], include_company),
    ).fetchone()
    if current is None or not current_db(db, account["id"], event_id):
        raise ProviderError("work-status-context-changed")
    return current


def _visible_task(db, account, task_id, *, home_draft=None):
    from .presence import private_action
    from .privacy import blocked

    if task_id is None or blocked(db, account["id"], task_id):
        return None
    if home_draft is None and private_action(db, account["id"], task_id):
        return None
    row = db.execute(
        "SELECT t.*, a.sms_provider,s.kind AS schedule_kind,s.enabled AS schedule_enabled,s.next_at AS schedule_next_at,"
        "EXISTS(SELECT 1 FROM activity a WHERE a.account_id=t.account_id "
        "AND a.task_id=t.id AND a.event='cancellation-requested') AS cancellation_requested,"
        "EXISTS(SELECT 1 FROM revision_holds h WHERE h.target_id=t.id) AS held_for_revision "
        "FROM tasks t JOIN accounts a ON a.id=t.account_id LEFT JOIN schedules s ON s.id=t.id AND s.account_id=t.account_id "
        "AND s.kind=CASE json_extract(t.args,'$.name') "
        "WHEN 'reminder.create' THEN 'reminder' WHEN 'briefing.schedule' THEN 'briefing' END "
        "WHERE t.id=? AND t.account_id=? AND t.epoch=? AND t.kind='action' "
        "AND json_extract(t.args,'$.name') IS NOT 'tasks.task.reschedule' AND json_extract(t.args,'$.name') IS NOT 'tasks.task.complete' AND json_extract(t.args,'$.name') IS NOT 'briefing.prepare' "
        "AND ((? IS NULL AND NOT EXISTS(SELECT 1 FROM company_turns c JOIN owner_action_links l "
        "ON l.account_id=c.account_id AND l.event_id=c.event_id "
        "WHERE c.account_id=t.account_id AND l.action_id=t.id)) "
        "OR EXISTS(SELECT 1 FROM home_drafts d WHERE d.id=? AND d.account_id=t.account_id "
        "AND d.epoch=t.epoch AND d.review_id=t.id AND json_extract(t.args,'$.name')='gmail.send'))",
        (task_id, account["id"], account["epoch"], home_draft, home_draft),
    ).fetchone()
    if row is not None:
        try:
            value = _task(row)
            if value.get("schedule_kind") == "briefing":
                from .studio_briefing_time import has_revision, effective_current
                if has_revision(db, value["id"]):
                    schedule = db.execute("SELECT * FROM schedules WHERE id=? AND account_id=?",(value["id"],account["id"])).fetchone()
                    actual_account = db.execute("SELECT id,epoch,timezone FROM accounts WHERE id=? AND epoch=?",(account["id"],account["epoch"])).fetchone()
                    if not schedule or not actual_account or not effective_current(db,dict(actual_account),schedule):
                        return None
            return value
        except (TypeError, ValueError):
            pass
    return None


def _briefing_time_revised(db, schedule_id):
    from .studio_briefing_time import has_revision
    return has_revision(db,schedule_id)


def _briefing_schedule_status(db, account, now):
    """Inspect only current-epoch verified saved schedules visible to the owner.

    The caller has already checked the current authenticated owner turn. A
    prior proposal, missing receipt, private action or stale admission cannot
    establish a schedule. This read never accesses a provider or runs a job.
    """
    zone = db.execute(
        "SELECT timezone FROM accounts WHERE id=? AND enabled=1 AND epoch=?",
        (account["id"], account["epoch"]),
    ).fetchone()
    if zone is None:
        raise ProviderError("work-status-context-changed")
    timezone_name = zone[0]
    evidence = {
        "version": VERSION,
        "resolution": "briefing-schedule-status",
        "status_target": BRIEFING_SCHEDULE_TARGET,
        "as_of": utc(now),
        "coverage": "no-current-verified-schedule",
        "visible_schedule_limit": 8,
        "schedules": [],
    }
    rows = db.execute(
        "SELECT s.id,s.local_time,s.next_at,s.enabled FROM schedules s JOIN tasks t "
        "ON t.id=s.id AND t.account_id=s.account_id WHERE s.account_id=? AND s.kind='briefing' "
        "AND t.kind='action' AND t.epoch=? AND t.state='verified' "
        "ORDER BY s.enabled DESC,s.next_at,s.id LIMIT 8",
        (account["id"], account["epoch"]),
    ).fetchall()
    visible = []
    for row in rows:
        task = _visible_task(db, account, row["id"])
        try:
            if (
                task is None
                or task["schedule_kind"] != "briefing"
                or task["args"]["name"] != "briefing.schedule"
                or (task["args"]["arguments"]["local_time"] != row["local_time"] and not _briefing_time_revised(db,row["id"]))
                or task["result"]["schedule_id"] != row["id"]
                or row["enabled"] not in (0, 1)
                or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", row["local_time"])
                or type(row["next_at"]) not in (float, int)
                or not math.isfinite(row["next_at"])
            ):
                continue
            clock = datetime.strptime(row["local_time"], "%H:%M").strftime("%I:%M %p").lstrip("0")
            enabled = bool(row["enabled"])
            saved = schedule_status("briefing", enabled, row["next_at"], now, timezone_name)
            exact = {
                "schedule_id": row["id"],
                "local_time": row["local_time"],
                "timezone": timezone_name,
                "enabled": enabled,
                "next_at": utc(row["next_at"]) if enabled else None,
                "due": enabled and row["next_at"] <= now,
            }
        except (KeyError, TypeError, ValueError, OverflowError, OSError):
            continue
        visible.append((clock, saved, exact))
    if visible:
        evidence["coverage"] = "current-visible-verified-saved-schedules"
        evidence["schedules"] = [item[2] for item in visible]
        active = [item for item in visible if item[2]["enabled"]]
        if not active:
            return "The daily briefing schedule I can verify is off.", evidence
        if len(active) == 1:
            clock, saved, exact = active[0]
            reply = f"The saved daily briefing I can verify is set for {clock} local time. {saved}"
            if exact["due"]:
                reply += " That does not confirm delivery."
            return reply, evidence
        # Render only verified visible rows; do not count or describe hidden
        # schedules. Keep the phone reply bounded even for many saved jobs.
        lines = ["I can verify these saved daily briefing schedules:"]
        lines.extend(f"{clock} local time. {saved}" for clock, saved, _ in active[:4])
        lines.append("These are saved schedules, not delivery confirmations. Open activity for details.")
        return " ".join(lines), evidence
    pending_ids = db.execute(
        "SELECT id FROM tasks WHERE account_id=? AND epoch=? AND kind='action' "
        "AND json_extract(args,'$.name')='briefing.schedule' AND state IN ('proposed','waiting','running') "
        "AND expires>? ORDER BY created DESC,id LIMIT 8",
        (account["id"], account["epoch"], now),
    )
    for row in pending_ids:
        task = _visible_task(db, account, row[0])
        if (
            task is not None
            and not task["cancellation_requested"]
            and not _expired_before_dispatch(task, now)
        ):
            evidence["setup_pending"] = True
            return (
                "A briefing setup is pending, but I don't have a confirmed saved daily briefing schedule in this context.",
                evidence,
            )
    return "I don't have a verified daily briefing schedule in this context.", evidence


def _prior_boundary(current):
    boundary = current["prior_message_id"]
    return current["id"] - 1 if boundary is None else min(boundary, current["id"] - 1)


def _recent_action_links(db, account_id, current):
    from .studio_conversation_focus import same_focus

    rows = db.execute(
        "SELECT l.action_id,m.event_id FROM messages m JOIN owner_action_links l "
        "ON l.account_id=m.account_id AND l.event_id=m.event_id "
        "WHERE m.account_id=? AND m.role='user' AND m.id<=? AND m.created>=? "
        "AND NOT EXISTS(SELECT 1 FROM company_turns c WHERE c.account_id=m.account_id AND c.event_id=m.event_id) "
        "ORDER BY m.id DESC LIMIT 6",
        (account_id, _prior_boundary(current), current["created"] - _RECENT_WORK_SECONDS),
    ).fetchall()
    return [row for row in rows if same_focus(db, account_id, current["event_id"], row["event_id"])]


def _owner_ids(current):
    return {match.lower() for match in _OWNER_ID.findall(current["content"])}


def _in_family(task, kinds):
    if kinds is None:
        return True
    args = task["args"]
    name = args.get("name") if isinstance(args, dict) else None
    return isinstance(name, str) and name in kinds


def _linked_status_tasks(db, account, current, kinds=None):
    """Follow only work that the current context could have referred to at intake."""
    from .presence import current_db
    from .revisions import latest_target

    account_id = account["id"]
    boundary = _prior_boundary(current)
    selected = {}
    changed = False
    for link in _recent_action_links(db, account_id, current):
        if not current_db(db, account_id, link["event_id"]):
            continue
        original = _visible_task(db, account, link["action_id"])
        if original is None or not _in_family(original, kinds):
            continue
        target = latest_target(db, account_id, original["id"], before_message_id=boundary)
        if target is None:
            changed = True
            continue
        task = original if target == original["id"] else _visible_task(db, account, target)
        if task is not None and _in_family(task, kinds):
            selected[target] = task
    return list(selected.values()), changed


def _selection_changed(now, task_id=None):
    evidence = {"version": VERSION, "resolution": "selection-changed", "as_of": utc(now)}
    if task_id is not None:
        evidence["task_id"] = task_id
    return "That request changed. Ask me again for its current status.", evidence


def _render_bound(db, task, account, current, now, channel):
    from .revisions import latest_target

    target = task["id"]
    if target not in _owner_ids(current) and latest_target(db, account["id"], target) != target:
        return _selection_changed(now, target)
    if calendar_open_times.recognizes(current["content"]):
        return _render_open_times(task, account, now, channel)
    rechecked = is_recheck_followup(current["content"]) or (
        channel == "sms" and recheck_task_id(current["content"]) == target
    )
    return _render(db, task, account, now, channel, rechecked=rechecked)


def _render_open_times(task, account, now, channel):
    evidence = {
        "version": VERSION,
        "task_id": task["id"],
        "as_of": utc(now),
        "state": task["state"],
        "stage": task["stage"],
    }
    if (
        not _in_family(task, {"calendar.availability"})
        or task["state"] != "verified"
        or task["held_for_revision"]
        or task["cancellation_requested"]
    ):
        return "I don't have a verified availability result from that check.", evidence | {
            "resolution": "open-times-unverified"
        }
    try:
        spoken = channel == "voice"
        limit = 2 if spoken else 3
        if (
            spoken
            and validate_communication(account["preferences"].get("communication", {}))["voice"]["speed"]
            < 0.75
        ):
            limit = 1
        reply, observed = calendar_open_times.render(
            task["result"],
            task["args"]["arguments"],
            created=task["created"],
            now=now,
            zone_name=account["timezone"],
            profile=effective_profile(account["preferences"], channel),
            spoken=spoken,
            limit=limit,
        )
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
        return "I couldn't verify the complete time window from that saved Calendar check.", evidence | {
            "resolution": "open-times-unverified"
        }
    return reply, evidence | {"resolution": "saved-open-times", "receipt_retrieved_at": observed.isoformat()}


def voice_handoff_focus(store, db, account, event_id, now):
    """Record one action from the preceding turn in this authenticated voice session."""
    from .calendar_plan import _prior_owner_turn, source_turn
    from .presence import current_db
    from .studio_conversation_focus import same_focus

    account_id = account["id"]
    turn = source_turn(db, account_id, event_id)
    previous = _prior_owner_turn(db, account_id, turn) if turn else None
    if (
        previous is None
        or not now - _RECENT_WORK_SECONDS <= previous["created"] <= now
        or not current_db(db, account_id, previous["event_id"])
        or not any(
            store._earlier_voice_handoff_events(db, account_id, event_id, question_event=previous["event_id"])
        )
    ):
        return None
    source = previous["event_id"]
    original, _ = store._voice_handoff_for_event(db, account_id, source)
    if original is not None and original["current"] and original["status_handoff"]:
        saved = json.loads(original["status_handoff"])
        return saved if same_focus(db, account_id, event_id, saved["source_event"]) else None
    links = db.execute(
        "SELECT action_id FROM owner_action_links WHERE account_id=? AND event_id=? LIMIT 2",
        (account_id, source),
    ).fetchall()
    if len(links) == 1 and _visible_task(db, account, links[0]["action_id"]) is not None:
        return {"source_event": source, "action_id": links[0]["action_id"]}
    return None


def _prior_work_turn(db, account_id, current):
    from .studio_conversation_focus import same_focus

    row = db.execute(
        "SELECT event_id,created,content FROM messages WHERE account_id=? AND role='user' AND id<=? "
        "ORDER BY id DESC LIMIT 1",
        (account_id, _prior_boundary(current)),
    ).fetchone()
    # Company home follow-ups have their own existing exact private context
    # boundary; this normal conversational focus cannot alter that contract.
    return (
        row
        if row
        and (
            current["company_context"] is not None
            or same_focus(db, account_id, current["event_id"], row["event_id"])
        )
        else None
    )


def _text_handoff_focus(store, db, account, current, previous, provider_time, binding):
    from .presence import current_db
    from .revisions import latest_target
    from .studio_conversation_focus import same_focus

    if previous is None or not previous["event_id"].startswith(("local-voice:", "voice:")):
        return None, None
    account_id = account["id"]
    handoff_event = previous["event_id"]
    handoff, _ = store._voice_handoff_for_event(db, account_id, handoff_event)
    if handoff is None or not handoff["status_handoff"]:
        return None, None
    if (
        provider_time is None
        or not handoff["current"]
        or handoff["state"] != "delivered"
        or handoff["binding"] != binding
        or not current_db(db, account_id, handoff_event)
        or not current_db(db, account_id, handoff["id"])
    ):
        return None, "handoff-unconfirmed"
    delivery = parse_provider_time(handoff["retrieved"])
    answered = min(current["created"], provider_time)
    if delivery is None or delivery > answered or previous["created"] > answered:
        return None, "handoff-unconfirmed"
    focus = json.loads(handoff["status_handoff"])
    target, source = focus["action_id"], focus["source_event"]
    if not same_focus(db, account_id, current["event_id"], source):
        return None, "selection-changed"
    link = db.execute(
        "SELECT 1 FROM owner_action_links l JOIN messages m ON m.account_id=l.account_id "
        "AND m.event_id=l.event_id AND m.role='user' WHERE l.account_id=? AND l.event_id=? AND l.action_id=? "
        "AND m.created BETWEEN ? AND ?",
        (account_id, source, target, current["created"] - _RECENT_WORK_SECONDS, previous["created"]),
    ).fetchone()
    if link is None or not current_db(db, account_id, source):
        return None, "selection-changed"
    task = _visible_task(db, account, target)
    if task is None or latest_target(db, account_id, target) != target:
        return None, "selection-changed"
    return task, None


def capture_followup(store, db, account, event_id, *, provider_time=None, binding=None):
    """Keep a short status question tied to the owner's visible work at intake."""
    try:
        current = _owner_turn(db, account, event_id, include_company=True)
    except ProviderError as error:
        if error.code != "work-status-context-changed":
            raise
        return {}
    if current["company_context"] is not None:
        return {}
    if calendar_open_times.recognizes(current["content"]):
        kinds = {"calendar.availability"}
        # A delayed provider turn must not acquire a Calendar action created
        # after the owner actually sent the question.
        cutoff = current["created"]
        if provider_time is not None:
            if not fresh_provider_time(provider_time, cutoff):
                return {"status_followup": "unavailable"}
            cutoff = min(cutoff, provider_time)
        explicit = calendar_open_times.explicit_id(current["content"])
        if explicit:
            task = _visible_task(db, account, explicit)
            if task is not None and _in_family(task, kinds) and task["created"] <= cutoff:
                return {"status_target": explicit, "status_followup": "bound"}
            return {"status_followup": "unavailable"}
        plausible, changed = _linked_status_tasks(db, account, current, kinds)
        if not calendar_open_times.names_calendar(current["content"]):
            # "That check" cannot silently jump over a different recent work
            # request to an older Calendar result. Explicit Calendar wording
            # narrows deliberately; otherwise ask which exact check.
            others, other_changed = _linked_status_tasks(db, account, current)
            if other_changed or any(task["created"] > cutoff for task in others):
                return {"status_followup": "selection-changed"}
            if any(not _in_family(task, kinds) for task in others):
                return {"status_followup": "ambiguous" if plausible else "unavailable"}
        if changed or any(task["created"] > cutoff for task in plausible):
            return {"status_followup": "selection-changed"}
        if len(plausible) == 1:
            return {"status_target": plausible[0]["id"], "status_followup": "bound"}
        return {"status_followup": "ambiguous" if plausible else "unavailable"}
    if provider_time is not None:
        prior = _prior_work_turn(db, account["id"], current)
        handoff, problem = _text_handoff_focus(store, db, account, current, prior, provider_time, binding)
        if handoff is not None:
            return {"status_target": handoff["id"], "status_followup": "bound"}
        if problem == "selection-changed":
            return {"status_followup": problem}
    plausible, changed = _linked_status_tasks(db, account, current)
    if changed:
        return {"status_followup": "selection-changed"}
    if not plausible:
        return {}
    if len(plausible) == 1:
        return {"status_target": plausible[0]["id"], "status_followup": "bound"}
    now = store.clock()
    running = [
        task["id"]
        for task in plausible
        if task["state"] == "running"
        and task["lease"]
        and min(task["lease_until"] or 0, task["expires"]) > now
    ]
    # A sole live lease can schedule the clarification during work, without
    # selecting that action as the answer to an ambiguous question.
    capture = {"status_followup": "ambiguous"}
    if len(running) == 1:
        capture["status_target"] = running[0]
    return capture


def is_recheck_followup(text):
    return _RECHECK_FOLLOWUP.fullmatch(text.strip().rstrip(".!?").rstrip()) is not None


def capture_recheck(store, db, account, event_id, *, channel, provider_time=None, binding=None):
    """Bind a request to recheck Google before later turns can change its meaning."""
    from .presence import current_db
    from .revisions import latest_target

    try:
        current = _owner_turn(db, account, event_id)
    except ProviderError:
        return {}
    prior = _prior_work_turn(db, account["id"], current)
    if provider_time is not None and (
        provider_time < current["created"] - _RECENT_WORK_SECONDS
        or (prior is not None and prior["created"] > provider_time)
    ):
        return {"recheck_followup": "selection-changed"}
    if channel == "sms":
        handoff, problem = _text_handoff_focus(store, db, account, current, prior, provider_time, binding)
        if problem is not None:
            return {"recheck_followup": problem}
        if handoff is not None:
            return {"recheck_target": handoff["id"]} if _in_family(handoff, _GOOGLE_WRITES) else {}
    if (
        prior is not None
        and prior["created"] >= current["created"] - _RECENT_WORK_SECONDS
        and current_db(db, account["id"], prior["event_id"])
    ):
        previous = prior["content"]
        focus = explicit_task_id(previous) or recheck_task_id(previous)
        if focus is None and (approval := re.fullmatch(r"(?i)approve\s+([a-f0-9]{32})", previous.strip())):
            focus = approval[1].lower()
        if focus is not None:
            task = _visible_task(db, account, focus)
            if task is None or not _in_family(task, _GOOGLE_WRITES):
                return {}
            if latest_target(db, account["id"], focus) != focus:
                return {"recheck_followup": "selection-changed"}
            return {"recheck_target": focus}
    candidates, changed = _linked_status_tasks(db, account, current, GOOGLE_CAPABILITIES)
    if changed:
        return {"recheck_followup": "selection-changed"}
    if len(candidates) > 1:
        return {"recheck_followup": "ambiguous"}
    if candidates and _in_family(candidates[0], _GOOGLE_WRITES):
        return {"recheck_target": candidates[0]["id"]}
    return {}


def capture_spoken_status(store, db, account, event_id, text, *, home_status_focus=None):
    if draft_id := home_recheck_id(text):
        return {"home_draft_id": draft_id} | capture_home_recheck(
            db, account, event_id, draft_id, None, channel="voice"
        )
    if is_recheck_followup(text):
        if home_status_focus is not None:
            if focused := _spoken_home_followup(db, account, event_id, home_status_focus):
                return focused
        return capture_recheck(store, db, account, event_id, channel="voice")
    if is_followup(text):
        return capture_followup(store, db, account, event_id)
    return None


def _home_reference(text):
    command = HOME_STATUS.fullmatch(text.strip())
    if command:
        return command[1].lower(), None, None
    if draft_id := home_recheck_id(text):
        return draft_id, None, None
    subjects = {
        next(value for value in match.groups() if value is not None) for match in _HOME_SUBJECT.finditer(text)
    }
    # A quoted subject may itself contain an address or an ID.
    remainder = _HOME_SUBJECT.sub(" ", text)
    emails = _HOME_ADDRESS.findall(remainder)
    addresses = {address.lower() for address in emails}
    ids = {value.lower() for value in _OWNER_ID.findall(_HOME_ADDRESS.sub(" ", remainder))}
    if (
        max(len(ids), len(addresses), len(subjects)) > 1
        or remainder.count("@") != len(emails)
        or re.search(_SUBJECT_LABEL, remainder, re.IGNORECASE)
    ):
        return None
    for recipient in _HOME_RECIPIENT.finditer(remainder):
        literal = remainder[recipient.end() :].lstrip().lstrip('"<“‘')
        if not _HOME_ADDRESS.match(literal):
            return None
    receiver = _HOME_RECEIVER.search(remainder)
    if receiver:
        literal = receiver[1].strip(' <>"')
        if literal.lower() not in {"she", "he", "they"} and not _HOME_ADDRESS.fullmatch(literal):
            return None
    return next(iter(ids), None), next(iter(addresses), None), next(iter(subjects), None)


def _home_status(db, account, turn, draft_id, now, channel):
    from .presence import home_review_context_current

    spoken_recheck = channel == "voice" and draft_id is not None and is_recheck_followup(turn["content"])
    reference = (draft_id, None, None) if spoken_recheck else _home_reference(turn["content"])
    evidence = {"version": VERSION, "as_of": utc(now)}
    ambiguous = (
        "Which home draft do you mean? Give me its exact recipient address, quoted subject, or draft ID.",
        evidence | {"resolution": "ambiguous"},
    )
    unavailable = (
        HOME_UNAVAILABLE,
        evidence | {"resolution": "unavailable"},
    )
    if reference is None:
        return ambiguous
    target, address, subject = reference
    rows = db.execute(
        "SELECT d.id,d.review_id,d.payload FROM home_drafts d JOIN company_state s ON s.account_id=d.account_id "
        "WHERE d.account_id=? AND d.epoch=? AND d.context=? AND s.context=d.context "
        "AND s.enabled=1 AND (?!='voice' OR s.muted=0) "
        "AND (d.id=? OR (? IS NULL AND d.created<=?)) "
        "AND (? IS NULL OR lower(json_extract(CASE WHEN json_valid(d.payload) THEN d.payload END,'$.to'))=?) "
        "AND (? IS NULL OR json_extract(CASE WHEN json_valid(d.payload) THEN d.payload END,'$.subject')=?) LIMIT 2",
        (
            account["id"],
            account["epoch"],
            turn["company_context"],
            channel,
            target,
            target,
            turn["created"],
            address,
            address,
            subject,
            subject,
        ),
    ).fetchall()
    if len(rows) > 1:
        return ambiguous
    if not rows or draft_id is not None and rows[0]["id"] != draft_id:
        return unavailable
    draft = rows[0]
    draft_id = draft["id"]
    if draft["review_id"] is None:
        return (
            "The draft is saved locally and hasn't been submitted for review.",
            evidence | {"home_draft_id": draft_id, "state": "queued-local"},
        )
    task = _home_review_task(db, account, draft)
    if task is None:
        return unavailable
    if (task["state"], task["stage"], task["error"]) == ("cancelled", "ready", "google-write-not-submitted"):
        reply = render_event(
            "status_write_not_submitted", preferences=account["preferences"], channel=channel
        )
        return (
            reply + " The draft is saved. Use HOME REVIEW with the draft ID after confirming the link.",
            evidence
            | {
                "home_draft_id": draft_id,
                "task_id": task["id"],
                "state": "review-required",
                "resolution": "not-dispatched",
            },
        )
    if task["state"] == "proposed" and not home_review_context_current(db, account["id"], task["id"]):
        return (
            "The earlier review is no longer active. Use HOME REVIEW with the draft ID for a fresh review.",
            evidence | {"home_draft_id": draft_id, "task_id": task["id"], "state": "review-required"},
        )
    reply, evidence = _render(
        db,
        task,
        account,
        now,
        channel,
        rechecked=spoken_recheck or home_recheck_id(turn["content"]) is not None,
    )
    return reply, evidence | {"home_draft_id": draft_id}


def _home_review_task(db, account, draft):
    task = _visible_task(db, account, draft["review_id"], home_draft=draft["id"])
    try:
        if task is not None and task["args"]["arguments"] == json.loads(draft["payload"]):
            return task
    except (KeyError, TypeError, ValueError):
        pass
    return None


def refresh(store, db, account, event_id, target_id, *, channel):
    """Render saved status for the task or home draft selected by the host."""
    current = _owner_turn(db, account, event_id, include_company=True)
    now = store.clock()
    if target_id == PENDING_REVIEWS_TARGET:
        if channel != "voice" or not _review_question(current["content"]):
            raise ProviderError("work-status-context-changed")
        return _overview(db, account, current, now, channel)
    if target_id == BRIEFING_SCHEDULE_TARGET:
        if current["company_context"] is not None or not is_briefing_schedule_query(current["content"]):
            raise ProviderError("work-status-context-changed")
        return _briefing_schedule_status(db, account, now)
    if target_id is None and is_overview(current["content"]):
        return _overview(db, account, current, now, channel)
    if current["company_context"] is not None:
        return _home_status(db, account, current, target_id, now, channel)
    if home_recheck_id(current["content"]) is not None:
        return HOME_UNAVAILABLE, {"version": VERSION, "resolution": "unavailable", "as_of": utc(now)}
    task = _visible_task(db, account, target_id)
    if task is None:
        if target_id is not None:
            latest = _saved_briefing(store, db, account, current, now, target_id=target_id)
            if latest is not None:
                return latest
        return UNAVAILABLE, {"version": VERSION, "resolution": "unavailable", "as_of": utc(now)}
    return _render_bound(db, task, account, current, now, channel)


def recheck_task_id(text):
    """Only an explicit owner text with an exact operation ID starts a provider check."""
    match = _RECHECK.fullmatch(text.strip().rstrip(".!?").rstrip())
    return match[1].lower() if match else None


def home_recheck_id(text):
    match = _HOME_RECHECK.fullmatch(text.strip().rstrip(".!?").rstrip())
    return match[1].lower() if match else None


def _home_recheck_draft(db, account, source, draft_id):
    return db.execute(
        "SELECT d.id,d.review_id,d.payload,COALESCE(s.link_changed_at,s.updated) AS link_since "
        "FROM home_drafts d JOIN company_state s ON s.account_id=d.account_id AND s.context=d.context "
        "WHERE d.id=? AND d.account_id=? AND d.epoch=? AND d.context=? "
        "AND s.enabled=1 AND s.muted=0 AND s.link='online'",
        (draft_id, account["id"], account["epoch"], source["company_context"]),
    ).fetchone()


def capture_home_recheck(db, account, event_id, draft_id, provider_time, *, channel="sms"):
    """Pin an issued home send to a fresh authenticated check after reconnect."""
    try:
        source = _owner_turn(db, account, event_id, include_company=True)
    except ProviderError:
        return {}
    sent_at = source["created"]
    if channel == "sms":
        if not fresh_provider_time(provider_time, sent_at):
            return {}
        sent_at = min(sent_at, provider_time)
    draft = _home_recheck_draft(db, account, source, draft_id)
    if draft is not None and sent_at > draft["link_since"]:
        task = _home_review_task(db, account, draft)
        if _recheckable(task) and task["created"] <= sent_at:
            return {"recheck_target": task["id"]}
    return {}


def _spoken_home_followup(db, account, event_id, focus):
    from .presence import current_db

    try:
        source = _owner_turn(db, account, event_id, include_company=True)
    except ProviderError:
        return {}
    prior = _prior_work_turn(db, account["id"], source)
    if (
        source["company_context"] is None
        or focus.played_at is None
        or focus.played_at > source["created"]
        or prior is None
        or prior["event_id"] != focus.event_id
        or prior["created"] < source["created"] - _RECENT_WORK_SECONDS
        or not current_db(db, account["id"], focus.event_id)
        or not db.execute(
            "SELECT 1 FROM local_voice_turns v JOIN local_voice_turns n ON n.session_id=v.session_id "
            "AND n.account_id=v.account_id JOIN home_drafts d ON d.account_id=v.account_id "
            "WHERE v.account_id=? AND v.event_id=? AND n.event_id=? AND v.state='played' "
            "AND d.id=? AND d.review_id=? AND d.epoch=? AND d.context=?",
            (
                account["id"],
                focus.event_id,
                event_id,
                focus.draft_id,
                focus.task_id,
                account["epoch"],
                source["company_context"],
            ),
        ).fetchone()
    ):
        return {}
    captured = capture_home_recheck(db, account, event_id, focus.draft_id, None, channel="voice")
    return {"home_draft_id": focus.draft_id} | captured


def _recheckable(task):
    return (
        task is not None
        and google_write_issuing(task)
        and not task["held_for_revision"]
        and isinstance(task["args"].get("arguments"), dict)
        and task["action_digest"] in (None, _action_digest(task["account_id"], task["id"], task["args"]))
        and (task["state"] == "uncertain" or _failed_google_dispatch(task) == "unconfirmed")
    )


def recheck(pilot, turn, account, target, route_current, *, home_draft=None):
    """Verify the saved effect and commit the text reply with its receipt."""
    store = pilot.store
    managed = turn.get("connector_lane") is True

    def live(db):
        return turn["expires"] > store.clock() and store.current(turn, _db=db) and route_current()

    def announce(db):
        due = store.clock() + 2
        expires = min(turn["expires"], turn["lease_until"])
        if due < expires:
            reply = render_event("google_recheck_running", preferences=account["preferences"], channel="sms")
            store._enqueue(
                db,
                account["id"],
                "sms",
                {"body": reply, "google_recheck_wait": turn["lease"]},
                turn["id"] + ":google-check-wait",
                due=due,
                parent=turn["id"],
                expires=expires,
            )

    def finish(db, reply, status):
        if not store.finish(
            turn,
            "verified",
            result={"reply": reply, "presentation": {"work_status": status}},
            reply=reply,
            _db=db,
        ):
            raise ProviderError("work-status-context-changed")
        if managed:
            db.execute(
                "UPDATE tasks SET state='cancelled',lease=NULL,error='google-check-finished' "
                "WHERE account_id=? AND parent=? AND kind='sms' AND stage='ready' "
                "AND state IN ('waiting','running') AND json_type(args,'$.google_recheck_wait')='text'",
                (account["id"], turn["id"]),
            )

    _recheck(
        pilot,
        account,
        turn["args"]["event_id"],
        target,
        turn["args"],
        live,
        channel="sms",
        finish=finish,
        announce=announce if managed and home_draft is None else None,
        home_draft=home_draft,
    )


def recheck_wait_current(store, db, notice):
    """Only the lease that began the exact read can publish its wait notice."""
    from .presence import current_db
    from .revisions import latest_target

    account_id, args, now = notice["account_id"], notice["args"], store.clock()
    parent = db.execute(
        "SELECT args FROM tasks WHERE id=? AND account_id=? AND epoch=? AND kind='conversation' "
        "AND state='running' AND lease=? AND lease_until>? AND expires>? "
        "AND json_extract(args,'$.messages_binding') IS ?",
        (
            notice["parent"],
            account_id,
            notice["epoch"],
            args["google_recheck_wait"],
            now,
            now,
            args.get("messages_binding"),
        ),
    ).fetchone()
    if parent is None or not current_db(db, account_id, notice["parent"]):
        return False
    source = json.loads(parent["args"])
    target = source.get("recheck_target")
    task = _visible_task(db, {"id": account_id, "epoch": notice["epoch"]}, target)
    return _recheckable(task) and (
        recheck_task_id(source["text"]) == target or latest_target(db, account_id, target) == target
    )


def recheck_spoken(pilot, account, event_id, intake, current):
    """Use the same read-only recovery under the active voice turn fence."""
    result = _recheck(
        pilot,
        account,
        event_id,
        intake.get("studio_calendar_recheck"),
        intake,
        lambda _: current(),
        channel="voice",
        home_draft=intake.get("home_draft_id"),
    )
    if result is None:
        raise ProviderError("voice-turn-interrupted")
    return result


def queue_spoken_recheck(pilot, account, event_id, intake, current):
    """Return a queued read or a saved answer under the current voice scope."""
    from .revisions import latest_target

    store, tokens = pilot.store, pilot.local_token_store
    account_id, target = account["id"], intake.get("recheck_target")
    home_draft = intake.get("home_draft_id")
    explicit = intake.get("studio_calendar_recheck")
    with store.db() as db:
        db.execute("BEGIN IMMEDIATE")
        if not current():
            raise ProviderError("voice-turn-interrupted")
        source = _owner_turn(db, account, event_id, include_company=True)
        if not _matches_recheck(source["content"], explicit, home_draft, "voice"):
            raise ProviderError("work-status-source-changed")
        task = _scoped_recheck_task(db, account, source, target, home_draft)
        if explicit is not None:
            from .studio_calendar_recheck import eligible

            if explicit != target or home_draft is not None or not eligible(pilot, db, account, target):
                task = None
        if (
            _recheckable(task)
            and account.get("sms_provider") != "local"
            and latest_target(db, account_id, target) == target
            and tokens is not None
            and pilot.connector is not None
            and store.google_connection_change(account_id, _db=db) is None
            and (subject := tokens.status(account_id).get("subject"))
        ):
            from .presence import current_db

            subject_digest = sha256(subject.encode()).hexdigest()
            now = store.clock()
            rows = db.execute(
                "SELECT t.id,m.event_id FROM tasks t JOIN messages m ON m.account_id=t.account_id "
                "AND m.event_id=json_extract(t.args,'$.event_id') AND m.role='user' "
                "WHERE t.account_id=? AND t.epoch=? AND t.parent=? AND t.kind='google_recheck' "
                "AND t.state IN ('waiting','running') AND t.expires>? "
                "AND json_extract(t.args,'$.subject_digest')=? "
                "AND json_extract(t.args,'$.home_draft_id') IS ?",
                (account_id, account["epoch"], target, now, subject_digest, home_draft),
            ).fetchall()
            job = next((row["id"] for row in rows if current_db(db, account_id, row["event_id"])), None)
            if job is None:
                args = {"event_id": event_id, "recheck_target": target, "subject_digest": subject_digest}
                if home_draft is not None:
                    args["home_draft_id"] = home_draft
                if explicit is not None:
                    args["studio_calendar_recheck"] = explicit
                job = store._enqueue(
                    db,
                    account_id,
                    "google_recheck",
                    args,
                    event_id,
                    parent=target,
                    expires=now + GOOGLE_RECHECK_TTL,
                )
            if not current():
                raise ProviderError("voice-turn-interrupted")
            if db.execute(
                "SELECT 1 FROM tasks WHERE id=? AND state IN ('waiting','running') "
                "AND expires>? AND json_extract(args,'$.subject_digest')=?",
                (job, now, subject_digest),
            ).fetchone():
                reply = render_event(
                    "google_recheck_queued", preferences=account["preferences"], channel="voice"
                )
                watch = {"job": job, "target": target}
                if home_draft is not None:
                    watch["home_draft_id"] = home_draft
                return reply, None, watch
        reply, status = _recheck_reply(
            store, db, account, source, event_id, target, intake, "voice", home_draft=home_draft
        )
        return reply, status, None


def run_spoken_recheck(pilot, job):
    store = pilot.store
    account_id = job["account_id"]
    pilot.sync_google_disconnect(account_id)
    args = job["args"]
    started = time.perf_counter()

    def live(db):
        return job["expires"] > store.clock() and store.current(job, _db=db)

    def finish(db, _reply, status):
        verified = status.get("state") == "verified" and status.get("receipt_retrieved_at") is not None
        timing = {"finished_at": utc(store.clock()), "check_ms": (time.perf_counter() - started) * 1000}
        if not store.finish(job, "verified" if verified else "uncertain", result=timing, _db=db):
            raise ProviderError("work-status-context-changed")

    if (
        _recheck(
            pilot,
            store.account(account_id),
            args["event_id"],
            args.get("studio_calendar_recheck"),
            args,
            live,
            channel="voice",
            finish=finish,
            subject_digest=args["subject_digest"],
            home_draft=args.get("home_draft_id"),
        )
        is None
    ):
        store.finish(job, "cancelled", error="work-status-context-changed")


def _recheck_reply(store, db, account, source, event_id, target, intake, channel, *, home_draft=None):
    if home_draft is not None:
        return refresh(store, db, account, event_id, home_draft, channel=channel)
    if source["company_context"] is not None or account.get("sms_provider") == "local":
        return UNAVAILABLE, {"version": VERSION, "resolution": "unavailable", "as_of": utc(store.clock())}
    if target is not None:
        return refresh(store, db, account, event_id, target, channel=channel)
    return "Which Google action should I recheck? Text RECHECK and the task ID.", {
        "version": VERSION,
        "resolution": intake.get("recheck_followup", "unavailable"),
        "as_of": utc(store.clock()),
    }


def _matches_recheck(text, explicit, home_draft, channel):
    if home_draft is not None:
        return home_recheck_id(text) == home_draft or (channel == "voice" and is_recheck_followup(text))
    return is_recheck_followup(text) if explicit is None else recheck_task_id(text) == explicit


def _scoped_recheck_task(db, account, source, target, home_draft):
    if source is None or target is None or account.get("sms_provider") == "local":
        return None
    if home_draft is not None:
        draft = _home_recheck_draft(db, account, source, home_draft)
        if draft is not None and draft["review_id"] == target:
            return _home_review_task(db, account, draft)
        return None
    return _visible_task(db, account, target) if source["company_context"] is None else None


def _recheck(
    pilot,
    account,
    event_id,
    explicit,
    intake,
    live,
    *,
    channel,
    finish=None,
    subject_digest=None,
    announce=None,
    home_draft=None,
):
    from .google import GoogleConnector
    from .revisions import latest_target, receipt_matches

    store, tokens = pilot.store, pilot.local_token_store
    account_id = account["id"]
    target = explicit if explicit is not None else intake.get("recheck_target")
    studio_target = intake.get("studio_calendar_recheck")

    def authorized_turn(db):
        if not live(db):
            return None
        try:
            source = _owner_turn(db, account, event_id, include_company=True)
        except ProviderError:
            return None
        return source if _matches_recheck(source["content"], explicit, home_draft, channel) else None

    with store.db() as db:
        source = authorized_turn(db)
        if source is None:
            return
        original = _scoped_recheck_task(db, account, source, target, home_draft)
        if studio_target is not None:
            from .studio_calendar_recheck import eligible

            if studio_target != target or home_draft is not None or not eligible(pilot, db, account, target):
                original = None

    subject = None
    if _recheckable(original) and tokens is not None and pilot.connector is not None:
        subject = tokens.status(account_id).get("subject")
        if subject_digest is not None and (
            not subject or sha256(subject.encode()).hexdigest() != subject_digest
        ):
            subject = None

    def can_read(db, source):
        if (
            tokens is None
            or subject is None
            or store.google_connection_change(account_id, _db=db) is not None
        ):
            return False
        if _scoped_recheck_task(db, account, source, target, home_draft) != original:
            return False
        if home_draft is None and explicit is None and latest_target(db, account_id, target) != target:
            return False
        if studio_target is not None:
            from .studio_calendar_recheck import eligible

            if studio_target != target or not eligible(pilot, db, account, target):
                return False
        return tokens.status(account_id).get("subject") == subject

    def current():
        with store.db() as db:
            return can_read(db, authorized_turn(db))

    evidence = None
    admitted = False
    if subject is not None:
        with store.db() as db:
            if announce is not None:
                db.execute("BEGIN IMMEDIATE")
            admitted = can_read(db, authorized_turn(db))
            if admitted and announce is not None:
                announce(db)
    if admitted:
        try:
            assert original is not None
            with pilot.connected(account_id) as connector:
                if isinstance(connector, GoogleConnector):
                    expected = original["args"].get("calendar_reschedule_source")
                    evidence = connector.reconcile(
                        original["args"]["name"],
                        original["args"]["arguments"],
                        target,
                        current,
                        **({"expected_reschedule_source": expected} if expected is not None else {}),
                    )
        except ProviderError:
            pilot.sync_google_disconnect(account_id)

    with store.db() as db:
        db.execute("BEGIN IMMEDIATE")
        source = authorized_turn(db)
        if source is None:
            return
        if (
            evidence is not None
            and original is not None
            and can_read(db, source)
            and receipt_matches(original, evidence)
        ):
            returned_at = parse_provider_time(evidence.retrieved_at)
            if returned_at is not None and returned_at <= store.clock() + 1:
                db.execute(
                    "UPDATE tasks SET state='verified',result=?,error=NULL WHERE id=? AND account_id=?",
                    (encode(evidence.as_dict()), target, account_id),
                )
                db.execute(
                    "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,'verified',?,?)",
                    (
                        account_id,
                        target,
                        encode(
                            {
                                "reconciled": True,
                                "source": "owner-voice" if channel == "voice" else "owner-text",
                            }
                        ),
                        store.clock(),
                    ),
                )
                if channel == "sms":
                    store.retire_unsubmitted_action_notice(db, account_id, target)
        reply, status = _recheck_reply(
            store, db, account, source, event_id, target, intake, channel, home_draft=home_draft
        )
        if finish is not None:
            finish(db, reply, status)
        return reply, status


def _saved_briefing(store, db, account, current, now, *, target_id=None):
    from .presence import private_action
    from .privacy import blocked

    row = db.execute(
        "SELECT t.id,t.parent,t.result,m.content,a.preferences FROM tasks t "
        "JOIN messages m ON m.account_id=t.account_id AND m.event_id=t.id "
        "JOIN accounts a ON a.id=t.account_id "
        "WHERE t.account_id=:account AND t.epoch=:epoch AND t.kind='briefing' AND t.state='verified' "
        "AND m.role='assistant' AND m.journal_reply=1 AND m.id<:turn AND m.created<=:received "
        "AND (:target IS NULL OR t.id=:target) ORDER BY m.id DESC LIMIT 1",
        {
            "account": account["id"],
            "epoch": account["epoch"],
            "turn": current["id"],
            "received": current["created"],
            "target": target_id,
        },
    ).fetchone()
    if (
        row is None
        or blocked(db, account["id"], row["id"])
        or (
            row["parent"] is not None
            and (
                blocked(db, account["id"], row["parent"]) or private_action(db, account["id"], row["parent"])
            )
        )
    ):
        return None
    preferences = json.loads(row["preferences"])
    evidence = {"version": VERSION, "task_id": row["id"], "as_of": utc(now)}
    try:
        result = json.loads(row["result"] or "null")
    except ValueError:
        result = None
    if not row["content"] or not store.briefing_snapshot_current(
        db, account["id"], result, preferences, now, reply=row["content"]
    ):
        return _BRIEFING_UNAVAILABLE, evidence | {"resolution": "briefing-unavailable"}
    return row["content"], evidence | {"resolution": "saved-briefing", "generated_at": result["generated_at"]}


def resolve_briefing(store, account, arguments, event_id):
    """Select the latest saved result that predates this authenticated turn."""
    from .engine import validate_arguments

    validate_arguments(CAPABILITIES[LATEST_BRIEFING_TOOL]["parameters"], arguments)
    with store.read_db() as db:
        current = _owner_turn(db, account, event_id)
        now = store.clock()
        result = _saved_briefing(store, db, account, current, now)
    return result or (
        _BRIEFING_UNAVAILABLE,
        {"version": VERSION, "resolution": "unavailable", "as_of": utc(now)},
    )


@dataclass(frozen=True)
class ForegroundWorkResult:
    message: str
    retrieved_at: str
    receipt: str


def _foreground_calendar_result(db, task, account, current, now):
    from .revisions import latest_target

    if (
        task["args"].get("name") != "calendar.availability"
        or task["held_for_revision"]
        or task["cancellation_requested"]
        or latest_target(db, account["id"], task["id"]) != task["id"]
    ):
        return None
    receipt = task["result"]
    if type(receipt) is not dict:
        return None
    retrieved_at = parse_provider_time(receipt.get("retrieved_at"))
    if retrieved_at is None or not current["created"] <= retrieved_at <= now + 1:
        return None
    message = render_receipt(
        "calendar.availability",
        receipt,
        task["args"].get("arguments"),
        profile=effective_profile(account["preferences"], "voice"),
        timezone=account["timezone"],
        foreground_availability=True,
        allow_fallback=False,
    )
    if message is None:
        return None
    fingerprint = sha256(json.dumps(receipt, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return ForegroundWorkResult(message, utc(retrieved_at), fingerprint)


def _foreground_local_result(db, task, account, current, event_id, now):
    """Narrate a terminal exact browser review without a new model/provider call.

    The normal foreground playback handshake rechecks this offer immediately
    before speaking. A long or incomplete receipt stays in the activity view.
    """
    from .revisions import latest_target

    args = task["args"]
    marker = args.get("local_review")
    if (
        type(marker) is not dict
        or marker.get("event_id") != event_id
        or task["held_for_revision"]
        or latest_target(db, account["id"], task["id"]) != task["id"]
        or task["action_digest"] != _action_digest(account["id"], task["id"], args)
    ):
        return None
    state, receipt = task["state"], task["result"]
    if state == "verified":
        if task["cancellation_requested"] or type(receipt) is not dict:
            return None
        name = args.get("name")
        if name == "reminder.create":
            from .studio_reminders import foreground_result

            local = foreground_result(db, task, account, received_at=current["created"], now=now)
            if local is None:
                return None
            message, reported_at = local
        else:
            retrieved_at = parse_provider_time(receipt.get("retrieved_at"))
            if retrieved_at is None or not current["created"] <= retrieved_at <= now + 1:
                return None
            if name in READ_OPERATIONS and not Store.external_read_receipt_current(
                db, account["id"], task["epoch"], args, receipt
            ):
                return None
            message = render_receipt(
                name,
                receipt,
                args.get("arguments"),
                profile=effective_profile(account["preferences"], "voice"),
                timezone=account["timezone"],
                spoken_status=True,
                spoken_preview_limit=1,
                foreground_availability=name == "calendar.availability",
                allow_fallback=False,
            )
            reported_at = utc(retrieved_at)
    elif state in {"failed", "uncertain", "cancelled"}:
        message, _ = _render(db, task, account, now, "voice")
        finished_at = db.execute(
            "SELECT MAX(created) FROM activity WHERE account_id=? AND task_id=? AND event=?",
            (account["id"], task["id"], state),
        ).fetchone()[0]
        if finished_at is None:
            return None
        reported_at = utc(finished_at)
    else:
        return None
    if not message or len(message) > 500:
        return None
    proof = sha256(encode([state, receipt, task["error"], message, reported_at]).encode()).hexdigest()
    return ForegroundWorkResult(message, reported_at, proof)


def _recheck_progress(store, db, account, event_id, task_id, job_id, *, include_result):
    from .revisions import latest_target

    account_id, now = account["id"], store.clock()
    row = db.execute(
        "SELECT args,state,lease,lease_until,expires,result FROM tasks WHERE id=? AND account_id=? "
        "AND epoch=? AND parent=? AND kind='google_recheck'",
        (job_id, account_id, account["epoch"], task_id),
    ).fetchone()
    if row is None:
        return False, None
    args = json.loads(row["args"])
    home_draft = args.get("home_draft_id")
    current = _owner_turn(db, account, event_id, include_company=home_draft is not None)
    task = _scoped_recheck_task(db, account, current, task_id, home_draft)
    if (
        task is None
        or task["held_for_revision"]
        or latest_target(db, account_id, task_id) != task_id
        or store.google_connection_change(account_id, _db=db) is not None
    ):
        return False, None
    origin = _owner_turn(db, account, args["event_id"], include_company=home_draft is not None)
    if current["company_context"] != origin["company_context"] or not _matches_recheck(
        origin["content"], None, home_draft, "voice"
    ):
        return False, None
    state = row["state"]
    if state == "running" and row["lease"] and now < min(row["lease_until"], row["expires"]):
        reply = render_event("google_recheck_running", preferences=account["preferences"], channel="voice")
        return True, (row["lease"], reply, utc(now))
    if state in {"waiting", "running"}:
        return True, None
    if not include_result or state not in {"verified", "uncertain", "failed"}:
        return False, None
    if home_draft is not None:
        reply, status = _home_status(db, account, origin, home_draft, now, "voice")
    else:
        reply, status = _render_bound(db, task, account, current, now, "voice")
    result = json.loads(row["result"] or "null") or {}
    reported_at = status.get("receipt_retrieved_at") or result.get("finished_at") or utc(row["expires"])
    proof = sha256(
        encode(
            [state, task["result"], {key: value for key, value in status.items() if key != "as_of"}]
        ).encode()
    ).hexdigest()
    return True, ForegroundWorkResult(reply, reported_at, proof)


def foreground_progress(
    store, db, account, event_id, task_id, *, earlier=False, include_result=False, recheck_id=None
):
    """Observe the exact work allowed in the current voice scope."""
    if recheck_id is not None:
        return _recheck_progress(
            store, db, account, event_id, task_id, recheck_id, include_result=include_result
        )
    current = _owner_turn(db, account, event_id)
    task = _visible_task(db, account, task_id)
    now = store.clock()
    if (
        include_result
        and task is not None
        and "local_review" in task["args"]
        and task["state"] in {"verified", "failed", "uncertain", "cancelled"}
    ):
        result = _foreground_local_result(db, task, account, current, event_id, now)
        return result is not None, result
    if include_result and task is not None and task["state"] == "verified":
        result = _foreground_calendar_result(db, task, account, current, now)
        return result is not None, result
    if task is None or task["state"] not in {"proposed", "waiting", "running"}:
        return False, None
    if (
        task["state"] != "running"
        or task["stage"] not in {"ready", "issuing"}
        or not task["lease"]
        or not task["lease_until"]
        or now >= min(task["lease_until"], task["expires"])
        or task["cancellation_requested"]
        or task["held_for_revision"]
    ):
        return True, None
    if earlier:
        capability = task["args"]["name"].partition(".")[0]
        detail = _SPOKEN_PROGRESS_TOPICS.get(capability, "your earlier request")
        message = render_event("earlier_work_in_progress", detail, account["preferences"], "voice")
    else:
        message = render_event("in_progress", preferences=account["preferences"], channel="voice")
    return True, (task["lease"], message, utc(now))


def resolve(store, account, arguments, event_id, *, channel, context_reduced=False):
    """Select by the current owner turn or by recent journal links."""
    from .engine import validate_arguments

    validate_arguments(CAPABILITIES["task.status"]["parameters"], arguments)
    kinds = _FAMILIES[arguments.get("family", "any")]

    with store.db() as db:
        db.execute("BEGIN")
        current = _owner_turn(db, account, event_id)
        if arguments.get("family") == "briefing" and is_briefing_schedule_query(current["content"]):
            return _briefing_schedule_status(db, account, store.clock())
        # The model may invent a valid-looking ID or copy one from untrusted
        # history. Only the persisted current owner turn can name the target.
        owner_ids = _owner_ids(current)
        if len(owner_ids) > 1:
            return _AMBIGUOUS, {"version": VERSION, "resolution": "ambiguous", "as_of": utc(store.clock())}
        if owner_ids:
            (target,) = owner_ids
            task = _visible_task(db, account, target)
            tasks = [task] if task is not None and _in_family(task, kinds) else []
        else:
            tasks, changed = _linked_status_tasks(db, account, current, kinds)
            if changed:
                return _selection_changed(store.clock())
        if len(tasks) == 1:
            return _render(db, tasks[0], account, store.clock(), channel)
    if not tasks:
        reply = (
            render_event("model_context_reference", preferences=account["preferences"], channel=channel)
            if context_reduced and not owner_ids
            else UNAVAILABLE
        )
        return (
            reply,
            {"version": VERSION, "resolution": "unavailable", "as_of": utc(store.clock())},
        )
    return (
        _AMBIGUOUS,
        {"version": VERSION, "resolution": "ambiguous", "as_of": utc(store.clock())},
    )
