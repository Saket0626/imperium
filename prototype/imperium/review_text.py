"""Parse one human review answer. Nothing here writes or infers a time.

The field argument is the question being asked. A whole-message command is
not a field value. Signup has no confirmed state. Dates and instants must
already carry their own numbers and offset.
"""

from __future__ import annotations

from .planning_time import TimeFault, parse_date, parse_instant


_TEXT_CAP = 1024
_TITLE_CAP = 256
_REASONS = frozenset({"text", "field", "json", "phrase", "signup", "time", "bounds"})
_FIELDS = frozenset({
    "title", "role", "applicability", "signup", "time_form", "date",
    "start", "end", "earliest", "deadline", "minutes", "confirmation",
})
_COMMANDS = {
    "cancel review": "cancel",
    "preview review": "preview",
    "use suggested title and role": "accept-labels",
    "keep unresolved": "unresolved",
}
_CONFIRM = frozenset({"confirm review", "save reviewed plan"})
_SIGNUP_REJECT = frozenset({
    "confirmed", "already registered", "alreadyregistered",
    "signup confirmed", "confirmed signup",
})
_ROLES = {
    "assignment": "assignment-due",
    "assignment due": "assignment-due",
    "assignment-due": "assignment-due",
    "fixed event": "fixed-event",
    "fixed-event": "fixed-event",
    "class": "fixed-event",
    "meeting": "fixed-event",
    "appointment": "fixed-event",
    "exam": "exam-sitting",
    "exam sitting": "exam-sitting",
    "exam-sitting": "exam-sitting",
    "registration": "registration-deadline",
    "registration deadline": "registration-deadline",
    "registration-deadline": "registration-deadline",
    "reply": "reply-needed",
    "reply needed": "reply-needed",
    "reply-needed": "reply-needed",
    "awaiting reply": "response-awaited",
    "waiting for a response": "response-awaited",
    "response-awaited": "response-awaited",
    "action": "action-request",
    "action request": "action-request",
    "other action": "action-request",
    "action-request": "action-request",
}
_APPLICABILITY = {
    "applies": "applicable",
    "applicable": "applicable",
    "conditional": "contingent",
    "contingent": "contingent",
    "unknown": "unknown",
}
_SIGNUP = {
    "not required": "not-required",
    "no": "not-required",
    "not-required": "not-required",
    "pending": "pending",
    "unknown": "unknown",
}
_FORMS = {"unresolved":"unresolved", "unknown":"unresolved", "date":"date",
          "date only":"date", "instant":"instant", "exact":"instant", "exact time":"instant"}
_INSTANTS = frozenset({"start", "end", "earliest", "deadline"})


class ReviewTextFault(ValueError):
    """Bounded reason. The message never includes the answer."""

    def __init__(self, reason):
        if reason not in _REASONS:
            raise ValueError("unknown review text reason")
        self.reason = reason
        super().__init__(reason)


def parse(text, field):
    """Return one action, or raise ReviewTextFault with a fixed reason."""
    stripped = _text(text)
    if type(field) is not str or field not in _FIELDS:
        raise ReviewTextFault("field")
    normalized = stripped.casefold()
    if normalized in _SIGNUP_REJECT:
        raise ReviewTextFault("signup")
    if normalized in _COMMANDS:
        return {"action": _COMMANDS[normalized]}
    if normalized == 'clear relation':
        return _patch('work_key', None)
    if normalized == 'relate as' or normalized.startswith('relate as '):
        key = stripped[len('relate as'):].strip()
        if not key or any(not char.isprintable() for char in key):
            raise ReviewTextFault('phrase')
        if len(key.encode('utf-8')) > 80:
            raise ReviewTextFault('bounds')
        return _patch('work_key', key)
    if normalized in _CONFIRM:
        if field != "confirmation":
            raise ReviewTextFault("phrase")
        return {"action": "confirm"}
    if normalized == "no" and field == "applicability":
        return {"action":"cancel"}
    if normalized == "yes":
        if field == "applicability":
            return _patch("applicability", "applicable")
        if field == "confirmation":
            return {"action": "confirm"}
        raise ReviewTextFault("phrase")
    return _patch(field, _value(field, normalized, stripped))


def _text(text):
    if type(text) is not str or "\x00" in text:
        raise ReviewTextFault("text")
    try:
        raw = text.encode("utf-8")
    except UnicodeEncodeError:
        raise ReviewTextFault("text") from None
    if len(raw) > _TEXT_CAP:
        raise ReviewTextFault("bounds")
    stripped = text.strip()
    if not stripped:
        raise ReviewTextFault("text")
    if stripped[0] in "{[" or ("{" in stripped and "}" in stripped):
        raise ReviewTextFault("json")
    return stripped


def _patch(field, value):
    return {"action": "patch", "human": {field: value}}


def _value(field, normalized, stripped):
    if field == "title":
        if len(stripped.encode("utf-8")) > _TITLE_CAP:
            raise ReviewTextFault("bounds")
        return stripped
    if field == "role":
        if normalized not in _ROLES:
            raise ReviewTextFault("phrase")
        return _ROLES[normalized]
    if field == "applicability":
        if normalized not in _APPLICABILITY:
            raise ReviewTextFault("phrase")
        return _APPLICABILITY[normalized]
    if field == "signup":
        if normalized not in _SIGNUP:
            raise ReviewTextFault("phrase")
        return _SIGNUP[normalized]
    if field == "time_form":
        if normalized not in _FORMS:
            raise ReviewTextFault("phrase")
        return _FORMS[normalized]
    if field == "date":
        _planning(lambda: parse_date(stripped))
        return stripped
    if field in _INSTANTS:
        if field == "deadline" and normalized == "unknown":
            return None
        _planning(lambda: parse_instant(stripped, None))
        return stripped
    if field == "minutes":
        for suffix in (" minutes", " minute", " mins", " min"):
            if normalized.endswith(suffix):
                normalized = normalized[:-len(suffix)]
                break
        if normalized == "unknown":
            return None
        if not normalized.isascii() or not normalized.isdigit() or (
                len(normalized) > 1 and normalized.startswith("0")):
            raise ReviewTextFault("phrase")
        value = int(normalized)
        if not 1 <= value <= 2880:
            raise ReviewTextFault("bounds")
        return value
    raise ReviewTextFault("phrase")


def _planning(check):
    try:
        check()
    except TimeFault:
        raise ReviewTextFault("time") from None
