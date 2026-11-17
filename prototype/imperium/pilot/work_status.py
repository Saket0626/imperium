"""Read-only, owner/context-bound task status; model text never supplies evidence."""

from datetime import datetime, timezone
import json
import re

from .profiles import effective_profile, render_event
from .receipts import render_receipt
from .store import utc


VERSION = "vance-work-status-v1"
_EXPLICIT = re.compile(r"(?:work )?status\s+([a-f0-9]{32})", re.IGNORECASE)
_MAIL = {"gmail.send", "gmail.reply"}
_CALENDAR = {"calendar.create", "calendar.update"}
_QUESTIONS = {
    "did you send it": _MAIL,
    "did you send the email": _MAIL,
    "was the email sent": _MAIL,
    "has it been delivered": _MAIL,
    "did you book it": _CALENDAR,
    "did you schedule it": _CALENDAR,
    "did you check my calendar": {"calendar.availability", "calendar.list"},
    "did it go through": None,
    "is it done": None,
    "what's the status": None,
    "what is the status": None,
    "did you cancel it": None,
}


def _task(row):
    task = dict(row)
    for field in ("args", "result"):
        task[field] = json.loads(task[field]) if task[field] else None
    return task


def _render(task, account, now, channel):
    preferences = account["preferences"]
    state, stage = task["state"], task["stage"]
    evidence = {"version": VERSION, "task_id": task["id"], "state": state, "stage": stage, "as_of": utc(now)}
    if state == "verified":
        receipt = task.get("result")
        try:
            retrieved = datetime.fromisoformat(receipt["retrieved_at"].replace("Z", "+00:00"))
            if retrieved.tzinfo is None or retrieved.timestamp() > now + 1:
                raise ValueError()
            reply = render_receipt(
                task["args"]["name"],
                receipt,
                task["args"]["arguments"],
                profile=effective_profile(preferences, channel),
                timezone=account["timezone"],
            )
            evidence["receipt_retrieved_at"] = retrieved.astimezone(timezone.utc).isoformat()
            return "Last saved result: " + reply + " No new provider check was made.", evidence
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
            pass
    if state == "uncertain" or stage == "issuing" and state not in {"verified", "failed"}:
        return render_event(
            "uncertain",
            "An attempt may have reached the provider. Check the activity and reconcile before retrying.",
            preferences,
            channel,
        ), evidence
    if state == "proposed" and stage == "ready":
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
        return render_event(
            "failed",
            "A completed effect wasn't verified. Review activity before retrying.",
            preferences,
            channel,
        ), evidence
    return render_event(
        "uncertain",
        "The saved evidence does not establish the result. Check activity before retrying.",
        preferences,
        channel,
    ), evidence


def respond(store, account, text, event_id, *, channel):
    normalized = text.strip().lower().rstrip(".!?").strip()
    explicit = _EXPLICIT.fullmatch(normalized)
    if explicit is None and normalized not in _QUESTIONS:
        return None
    from .privacy import blocked
    from .revisions import latest_target

    with store.db() as db:
        live = db.execute("SELECT enabled,epoch FROM accounts WHERE id=?", (account["id"],)).fetchone()
        if (
            not live
            or not live["enabled"]
            or live["epoch"] != account["epoch"]
            or blocked(db, account["id"], event_id)
        ):
            return None  # The caller's existing current/epoch fence rejects stale work.
        if db.execute(
            "SELECT 1 FROM company_turns WHERE account_id=? AND event_id=?", (account["id"], event_id)
        ).fetchone():
            return None
        if explicit:
            targets = [explicit[1]]
        else:
            current = db.execute(
                "SELECT id FROM messages WHERE account_id=? AND event_id=? AND role='user'",
                (account["id"], event_id),
            ).fetchone()
            if current is None:
                return None
            rows = db.execute(
                "SELECT l.action_id FROM messages m JOIN owner_action_links l ON l.account_id=m.account_id AND l.event_id=m.event_id "
                "WHERE m.account_id=? AND m.role='user' AND m.id<? AND m.created>=? "
                "AND NOT EXISTS(SELECT 1 FROM company_turns c WHERE c.account_id=m.account_id AND c.event_id=m.event_id) "
                "ORDER BY m.id DESC LIMIT 6",
                (account["id"], current["id"], store.clock() - 900),
            ).fetchall()
            targets = list(dict.fromkeys(latest_target(db, account["id"], row[0]) for row in rows))
        tasks = []
        for target in targets:
            if target is None or blocked(db, account["id"], target):
                continue
            row = db.execute(
                "SELECT * FROM tasks WHERE id=? AND account_id=? AND epoch=? AND kind='action'",
                (target, account["id"], account["epoch"]),
            ).fetchone()
            if row is None:
                continue
            # Private/company work cannot be retrieved by a normal-channel ID.
            if db.execute(
                "SELECT 1 FROM company_turns c JOIN owner_action_links l ON l.account_id=c.account_id AND l.event_id=c.event_id WHERE l.account_id=? AND l.action_id=?",
                (account["id"], target),
            ).fetchone():
                continue
            try:
                task = _task(row)
                kinds = None if explicit else _QUESTIONS[normalized]
                if kinds is None or task["args"]["name"] in kinds:
                    tasks.append(task)
            except (KeyError, TypeError, ValueError):
                continue
    if not tasks:
        return (
            "That work isn't available in this context. Check the task ID in activity.",
            {"version": VERSION, "resolution": "unavailable", "as_of": utc(store.clock())},
        )
    if len(tasks) != 1:
        return (
            "Which task do you mean? Give me its task ID from activity.",
            {"version": VERSION, "resolution": "ambiguous", "as_of": utc(store.clock())},
        )
    return _render(tasks[0], account, store.clock(), channel)
