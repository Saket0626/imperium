"""Human planning fields checked against one quoted candidate.

The quote stays with the caller. Nothing here reads a store, chooses a
signup, or decides that a quoted condition was satisfied. Eligible output is
only a day-plan hard interval or work row.
"""

from __future__ import annotations

from .planning_time import TimeFault, parse_date, parse_instant


_FAULTS = frozenset({"schema", "bounds", "range", "time", "quote"})
_ROLES = frozenset({
    "assignment-due", "exam-sitting", "fixed-event", "registration-deadline", "reply-needed", "action-request",
    "response-awaited",
})
_INTERVAL_ROLES = frozenset({"exam-sitting", "fixed-event"})
_APPLICABILITY = frozenset({"applicable", "contingent", "unknown"})
_SIGNUP = frozenset({"not-required", "pending", "unknown"})
_FORMS = frozenset({"unresolved", "date", "instant"})
_STATES = frozenset({"open", "blocked", "complete"})
_HUMAN = (
    "title", "role", "qualifier", "applicability", "signup", "time_form", "date",
    "start", "end", "earliest", "deadline", "minutes", "priority", "state", "work_key",
)
_INSTANTS = ("start", "end", "earliest", "deadline")
_REASONS = (
    "applicability-contingent", "applicability-unknown", "time-unresolved", "time-date",
    "signup-pending", "exam-signup-unknown", "event-signup-unknown", "event-state-not-open", "minutes-unknown",
)
_QUOTE_CAP = 768
_QUALIFIER_CAP = 768
_TITLE_CAP = 256
_KEY_CAP = 80
_ID_CAP = 128


class ReviewInputFault(ValueError):
    """Bounded review reason. The message is the reason and nothing else."""

    def __init__(self, reason):
        if reason not in _FAULTS:
            raise ValueError("unknown review input reason")
        self.reason = reason
        super().__init__(reason)


def validate_human(quote, human):
    """Return the caller's fields plus eligibility. The quote is not copied."""
    checked = _quote(quote)
    fields = _human(human, checked)
    reasons = _reasons(fields)
    return {**fields, "schedule_eligible": not reasons, "ineligible_reasons": reasons}


def planning_record(identifier, normalized):
    """Convert one eligible review into day-plan datetimes, or two empty lists."""
    record_id = _text(identifier, _ID_CAP)
    fields = _normalized(normalized)
    if _reasons(fields):
        return {"hard": [], "work": []}
    title = fields["title"]
    if fields["role"] in _INTERVAL_ROLES:
        return {"hard": [{
            "id": record_id,
            "title": title,
            "start": parse_instant(fields["start"], None),
            "end": parse_instant(fields["end"], None),
        }], "work": []}
    return {"hard": [], "work": [{
        "id": record_id,
        "title": title,
        "minutes": fields["minutes"],
        "earliest": parse_instant(fields["earliest"], None),
        "deadline": _optional_parsed(fields["deadline"]),
        "priority": fields["priority"],
        "state": fields["state"],
    }]}


def _human(human, quote):
    if type(human) is not dict or set(human) != set(_HUMAN):
        raise ReviewInputFault("schema")
    title = _text(human["title"], _TITLE_CAP)
    role = _enum(human["role"], _ROLES)
    qualifier = _qualifier(human["qualifier"], quote)
    applicability = _enum(human["applicability"], _APPLICABILITY)
    signup = _enum(human["signup"], _SIGNUP)
    time_form = _enum(human["time_form"], _FORMS)
    date, instants = _times(time_form, role, human)
    minutes = _minutes(human["minutes"])
    if role == "response-awaited" and (time_form != "unresolved" or minutes is not None or signup != "not-required"):
        raise ReviewInputFault("schema")
    if role in _INTERVAL_ROLES and time_form == "instant" and minutes is not None:
        raise ReviewInputFault("schema")
    priority = _priority(human["priority"])
    state = _enum(human["state"], _STATES)
    work_key = _work_key(human["work_key"])
    return {
        "title": title, "role": role, "qualifier": qualifier, "applicability": applicability,
        "signup": signup, "time_form": time_form, "date": date, "start": instants["start"],
        "end": instants["end"], "earliest": instants["earliest"], "deadline": instants["deadline"],
        "minutes": minutes, "priority": priority, "state": state, "work_key": work_key,
    }


def _normalized(value):
    if type(value) is not dict or set(value) != {* _HUMAN, "schedule_eligible", "ineligible_reasons"}:
        raise ReviewInputFault("schema")
    if type(value["schedule_eligible"]) is not bool or type(value["ineligible_reasons"]) is not list:
        raise ReviewInputFault("schema")
    fields = _human({key: value[key] for key in _HUMAN}, None)
    reasons = _reasons(fields)
    if value["schedule_eligible"] is not (not reasons) or value["ineligible_reasons"] != reasons:
        raise ReviewInputFault("schema")
    return fields


def _reasons(fields):
    reasons = []
    if fields["applicability"] == "contingent":
        reasons.append("applicability-contingent")
    elif fields["applicability"] == "unknown":
        reasons.append("applicability-unknown")
    if fields["role"] == "response-awaited":
        reasons.append("response-awaited")
        return reasons
    if fields["time_form"] == "unresolved":
        reasons.append("time-unresolved")
    elif fields["time_form"] == "date":
        reasons.append("time-date")
    if fields["signup"] == "pending":
        reasons.append("signup-pending")
    if fields["role"] == "exam-sitting" and fields["signup"] == "unknown":
        reasons.append("exam-signup-unknown")
    if fields["role"] == "fixed-event" and fields["signup"] == "unknown":
        reasons.append("event-signup-unknown")
    if fields["role"] == "fixed-event" and fields["state"] != "open":
        reasons.append("event-state-not-open")
    if fields["role"] not in _INTERVAL_ROLES and fields["minutes"] is None:
        reasons.append("minutes-unknown")
    return reasons


def _times(time_form, role, human):
    if time_form == "unresolved":
        _absent(human["date"])
        for name in _INSTANTS:
            _absent(human[name])
        return None, {name: None for name in _INSTANTS}
    if time_form == "date":
        for name in _INSTANTS:
            _absent(human[name])
        return _date(human["date"]), {name: None for name in _INSTANTS}
    _absent(human["date"])
    if role in _INTERVAL_ROLES:
        start, end = _instant(human["start"]), _instant(human["end"])
        _absent(human["earliest"])
        _absent(human["deadline"])
        if _parsed(end) <= _parsed(start):
            raise ReviewInputFault("range")
        return None, {"start": start, "end": end, "earliest": None, "deadline": None}
    _absent(human["start"])
    _absent(human["end"])
    earliest = _instant(human["earliest"])
    deadline = _optional_instant(human["deadline"])
    if deadline is not None and _parsed(deadline) < _parsed(earliest):
        raise ReviewInputFault("range")
    return None, {"start": None, "end": None, "earliest": earliest, "deadline": deadline}


def _quote(value):
    if type(value) is not str or "\x00" in value:
        raise ReviewInputFault("schema")
    try:
        size = len(value.encode("utf-8"))
    except UnicodeError:
        raise ReviewInputFault("schema") from None
    if size > _QUOTE_CAP:
        raise ReviewInputFault("bounds")
    return value


def _qualifier(value, quote):
    if value is None:
        return None
    if type(value) is not str or "\x00" in value:
        raise ReviewInputFault("schema")
    try:
        size = len(value.encode("utf-8"))
    except UnicodeError:
        raise ReviewInputFault("schema") from None
    if size == 0:
        raise ReviewInputFault("schema")
    if size > _QUALIFIER_CAP:
        raise ReviewInputFault("bounds")
    if quote is not None and value not in quote:
        raise ReviewInputFault("quote")
    return value


def _text(value, cap):
    if type(value) is not str or "\x00" in value:
        raise ReviewInputFault("schema")
    try:
        size = len(value.encode("utf-8"))
    except UnicodeError:
        raise ReviewInputFault("schema") from None
    if not 1 <= size <= cap:
        raise ReviewInputFault("bounds")
    return value


def _work_key(value):
    if value is None:
        return None
    checked = _text(value, _KEY_CAP)
    if not checked.strip():
        raise ReviewInputFault("schema")
    return checked


def _enum(value, allowed):
    if type(value) is not str or value not in allowed:
        raise ReviewInputFault("schema")
    return value


def _absent(value):
    if value is not None:
        raise ReviewInputFault("schema")


def _date(value):
    if type(value) is not str:
        raise ReviewInputFault("schema")
    try:
        parse_date(value)
    except TimeFault:
        raise ReviewInputFault("time") from None
    return value


def _instant(value):
    if type(value) is not str:
        raise ReviewInputFault("schema")
    try:
        parse_instant(value, None)
    except TimeFault:
        raise ReviewInputFault("time") from None
    return value


def _optional_instant(value):
    if value is None:
        return None
    return _instant(value)


def _optional_parsed(value):
    if value is None:
        return None
    return parse_instant(value, None)


def _parsed(value):
    return parse_instant(value, None)


def _minutes(value):
    if value is None:
        return None
    if type(value) is not int:
        raise ReviewInputFault("schema")
    if not 1 <= value <= 2880:
        raise ReviewInputFault("bounds")
    return value


def _priority(value):
    if type(value) is not int:
        raise ReviewInputFault("schema")
    if not 0 <= value <= 100:
        raise ReviewInputFault("bounds")
    return value
