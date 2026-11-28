"""Exact wall-clock selection and literal owner request for local reminders.

Time checking is a read-only UI operation. A selected instant does not create
or approve a task. The form's subsequent explicit owner text turn is parsed
without model inference and enters the existing local review/executor path.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import math
import re
import sqlite3
import time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .contracts import ProviderError
from .studio_reminders import KIND, MAX_FUTURE_SECONDS, _arguments, _session_state

VERSION = "studio-reminder-time-v1"
PREFIX = "Create local reminder at "
SEPARATOR = " with exact text "
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z", re.ASCII)
_CLOCK = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]\Z", re.ASCII)
_ZONE = re.compile(r"[A-Za-z0-9_+/-]{1,128}\Z", re.ASCII)
_CANONICAL = re.compile(
    re.escape(PREFIX)
    + r"(?P<at>[0-9]{4}-[0-9]{2}-[0-9]{2}T(?:[01][0-9]|2[0-3]):[0-5][0-9]:00[+-][0-9]{2}:[0-9]{2}) in (?P<zone>[A-Za-z0-9_+/-]{1,128})"
    + re.escape(SEPARATOR)
    + r"(?P<literal>.+)\Z",
    re.ASCII | re.DOTALL,
)
_ERRORS = (
    ValueError,
    TypeError,
    KeyError,
    AttributeError,
    OSError,
    OverflowError,
    ZoneInfoNotFoundError,
    ProviderError,
    sqlite3.Error,
)


def _valid_scalar(value, pattern):
    return type(value) is str and bool(pattern.fullmatch(value))


def wall_time(date, clock, timezone_name, now, choice=None):
    """Resolve exact minute precision using UTC round-trips, not guessed folds."""
    if (
        not _valid_scalar(date, _DATE)
        or not _valid_scalar(clock, _CLOCK)
        or not _valid_scalar(timezone_name, _ZONE)
        or type(now) not in (int, float)
        or not math.isfinite(now)
        or not (choice is None or type(choice) is str and choice in {"first", "second"})
    ):
        return None
    try:
        zone = ZoneInfo(timezone_name)
        naive = datetime.fromisoformat(date + "T" + clock)
        candidates = {}
        for fold in (0, 1):
            candidate = naive.replace(tzinfo=zone, fold=fold)
            utc = candidate.astimezone(timezone.utc)
            if utc.astimezone(zone).replace(tzinfo=None) != naive:
                continue
            candidates[utc.timestamp()] = candidate
        choices = []
        for index, (due, candidate) in enumerate(sorted(candidates.items())):
            instant = candidate.isoformat(timespec="seconds")
            # Future IANA minute offsets are explicit in the reviewed payload.
            if not re.fullmatch(r".+[+-][0-9]{2}:[0-9]{2}", instant, re.ASCII):
                return None
            choices.append(
                {
                    "choice": ("first", "second")[index] if len(candidates) == 2 else "only",
                    "instant": instant,
                    "utc": candidate.astimezone(timezone.utc).isoformat(timespec="seconds"),
                    "available": now < due < now + MAX_FUTURE_SECONDS,
                }
            )
        selected = None
        if not choices:
            status = "nonexistent"
        elif len(choices) == 2 and choice is None:
            status = "ambiguous"
        else:
            selected = (
                next((item for item in choices if item["choice"] == choice), None) if choice else choices[0]
            )
            if selected is None:
                return None
            status = "ready" if selected["available"] else "outside-window"
            if status != "ready":
                selected = None
        return {
            "version": VERSION,
            "status": status,
            "timezone": timezone_name,
            "date": date,
            "time": clock,
            "choices": choices,
            "selected": selected,
        }
    except _ERRORS:
        return None


def _owner_timezone(session, db, scope, generation):
    if (
        type(scope) is not int
        or scope < 0
        or type(generation) is not int
        or generation < 0
        or session.generation != generation
        or session.busy
        or session.listening_context is not None
        or session.local_review_enabled is not True
    ):
        return None
    state = _session_state(session, db, scope)
    if not state or not state["normal"]:
        return None
    row = db.execute(
        "SELECT timezone FROM accounts WHERE id=? AND epoch=? AND enabled=1 AND provisioned=1 AND sms_provider!='local'",
        (session.account_id, session.epoch),
    ).fetchone()
    return row["timezone"] if row else None


def check(session, scope, generation, date, clock, choice):
    """Current owner-local time preview, no task/approval/token/provider."""
    try:
        with session.lock:
            with session.store.read_db(timeout=0.05) as db:
                zone = _owner_timezone(session, db, scope, generation)
                if zone is None:
                    return None
                answer = wall_time(date, clock, zone, session.store.clock(), choice)
                if answer is None:
                    return None
            with session.store.read_db(timeout=0.05) as db:
                if _owner_timezone(session, db, scope, generation) != zone:
                    return None
            return answer
    except _ERRORS:
        return None


def recognizes(text):
    """Only the explicit form-language route; ordinary reminder chat stays AI-driven."""
    return type(text) is str and text.startswith(PREFIX) and SEPARATOR in text


def arguments(text, timezone_name, *, arrival, now):
    """Parse one exact form request, revalidating wall time and literal payload."""
    if not recognizes(text) or len(text) > 2000:
        raise ProviderError("invalid-reminder")
    match = _CANONICAL.fullmatch(text)
    if match is None or match["zone"] != timezone_name:
        raise ProviderError("reminder-time-zone-changed")
    try:
        at = match["at"]
        literal = json.loads(match["literal"])
        due, _ = _arguments({"at": at, "text": literal})
        preview = wall_time(at[:10], at[11:16], timezone_name, now)
        if preview is None or not any(
            item["instant"] == at and item["available"] for item in preview["choices"]
        ):
            raise ProviderError("reminder-time-invalid")
        if (
            type(arrival) not in (int, float)
            or not math.isfinite(arrival)
            or not arrival < due < arrival + MAX_FUTURE_SECONDS
        ):
            raise ProviderError("reminder-time-invalid")
        return {"at": at, "text": literal}
    except ProviderError:
        raise
    except _ERRORS:
        raise ProviderError("invalid-reminder") from None


def respond_exact(session, account, text, event_id, current, *, timings=None):
    """Existing normal local-review broker, only after an actual owner turn."""
    if not recognizes(text):
        return None
    if (
        session is None
        or session.local_review_enabled is not True
        or session.local_reminders_enabled is not True
        or session.crew_profile
        or getattr(session, "_carrier_live", None) is not None
        or account.get("sms_provider") == "local"
    ):
        return "The exact reminder form is only available in your normal local Studio session.", None
    if not current():
        raise ProviderError("voice-turn-interrupted")
    store, owner = session.store, session.account_id
    with store.read_db() as db:
        scope = session.context_generation(db)
        state = _session_state(session, db, scope)
        source = db.execute(
            "SELECT created,content,intake_timezone FROM messages WHERE account_id=? AND event_id=? AND role='user'",
            (owner, event_id),
        ).fetchone()
        saved_zone = db.execute(
            "SELECT timezone FROM accounts WHERE id=? AND epoch=?", (owner, session.epoch)
        ).fetchone()
    if not state or not state["normal"]:
        return "Normal reminders stay outside this private Company context.", None
    if source is None or source["content"] != text or not current():
        raise ProviderError("voice-turn-interrupted")
    if timings is not None:
        timings.update(
            model_ms=0.0,
            proposal_ms=0.0,
            planning_path="exact-owner-local-reminder-form",
            tool_state="not-dispatched",
        )
    try:
        if (
            saved_zone is None
            or saved_zone["timezone"] != account["timezone"]
            or source["intake_timezone"] != account["timezone"]
        ):
            raise ProviderError("reminder-time-zone-changed")
        args = arguments(text, account["timezone"], arrival=source["created"], now=store.clock())
    except ProviderError as error:
        return (
            "Your saved time zone changed. Reopen New reminder and check the exact time."
            if error.code == "reminder-time-zone-changed"
            else "That exact reminder time or text is no longer valid. Reopen New reminder and check it again."
        ), None
    from .voice_conversation import _propose_review

    def exact_current():
        if not current():
            return False
        with store.read_db() as db:
            state = _session_state(session, db, scope)
            row = db.execute(
                "SELECT timezone FROM accounts WHERE id=? AND epoch=?", (owner, session.epoch)
            ).fetchone()
            return bool(state and state["normal"] and row and row["timezone"] == account["timezone"])

    began = time.monotonic()
    action, route = _propose_review(
        session.pilot, account, event_id, KIND, args, current=exact_current, local_review=True
    )
    if timings is not None:
        timings["proposal_ms"] = (time.monotonic() - began) * 1000
    if not action or route != "LOCAL":
        return "That local reminder review is no longer available.", None
    return "Review the exact local reminder in this window. It has not been scheduled.", action
