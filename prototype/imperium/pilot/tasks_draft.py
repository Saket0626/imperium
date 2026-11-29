"""Non-executable, owner-selected Google Tasks conversational draft contract.

No provider data, authority, identity, list selection or action is accepted by
the model contract. Only an editable title and host-grounded date may emerge.
Session, grant and presentation checks belong to the calling Studio host.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .contracts import ProviderError
from .google_tasks_create_provider import MAX_TITLE
from .google_tasks_provider import _literal


VERSION = "tasks-conversational-draft-v2"
_REQUEST = re.compile(
    r"^(?:(?:please\s+)?(?:(?:can|could|would|will)\s+you\s+|(?:i\s+(?:want|need)\s+you\s+to\s+))?"
    r"(?:please\s+)?(?:create|add|make|draft|prepare)\s+"
    r"(?:(?:(?:me|a|an|one|new)\s+){0,3}google\s+tasks?(?:\s+task\b)?"
    r"|(?:(?:me|a|an|one|new)\s+){0,3}task\s+(?:in|to|on|for)\s+google\s+tasks\b"
    r"|(?:(?:something|a\s+to-do)\s+)?to\s+google\s+tasks\b))"
    r"(?=$|\s|[,:.!?])",
    re.I,
)
_ISO = r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
_EXACT_TAIL = re.compile(
    rf"(?:\s+|,\s*)(?:(?:due(?:\s+on)?|by|on|for)\s+)?(?P<date>{_ISO}|today|tomorrow)\s*[.!?]?$",
    re.I,
)
_TIME = re.compile(
    rf"(?<!\w)(?:{_ISO}|today|tomorrow|yesterday|tonight|this\s+(?:week|month|year)|"
    r"next|last|weekend|monday|tuesday|wednesday|thursday|friday|saturday|sunday|"
    r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|"
    r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|"
    r"noon|midnight|morning|afternoon|evening|due|deadline|soon|as\s+soon\s+as\s+possible|later|"
    r"eod|cob|asap|end\s+of\s+(?:the\s+)?day|close\s+of\s+business|business\s+hours|"
    r"(?:by|before|after|at)\s+(?:lunch(?:time)?|dinner(?:time)?|bedtime|sunset|sunrise)|"
    r"(?:in|within)\s+(?:a|an|one|two|three|four|five|six|seven|\d+)\s+(?:days?|weeks?|months?|years?|hours?|hrs?|minutes?|mins?|seconds?|secs?)|"
    r"(?:in|within)\s+\d+\s*(?:d|h|hrs?|m|mins?|s|secs?)|"
    r"(?:on|by|before|after|until|for)\s+(?:the\s+)?(?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|"
    r"eleventh|twelfth|thirteenth|fourteenth|fifteenth|sixteenth|seventeenth|eighteenth|nineteenth|twentieth|"
    r"twenty[- ](?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth)|thirtieth|thirty[- ]first)\b|"
    r"\d{1,2}[:/]\d{1,2}(?:[/\-]\d{2,4})?|\d{1,2}\s*(?:am|pm)|"
    r"(?:on|by|at|before|after|until)\s+(?:the\s+)?\d{1,2}\b|"
    r"\d{1,2}(?:st|nd|rd|th)|\d{4}[-/]\d{1,2}[-/]\d{1,2})(?!\w)",
    re.I,
)
_MIXED = re.compile(
    r"[;\r\n]|\b(?:and then|also|then also|as well as)\b|"
    r"(?:\b(?:and|then)\s+|[,.!?]\s+)(?:please\s+)?(?:create|add|draft|prepare|make|send|email|book|schedule|"
    r"delete|cancel|approve|pay|purchase|transfer|notify|post|publish|save|update|move|change|"
    r"check|search|connect|call|read|list|fetch|open|invite|share|submit)\b|"
    r"\b(?:two|multiple|several|another)\s+(?:google\s+)?tasks?\b",
    re.I,
)


@dataclass(frozen=True)
class Intent:
    date_state: str  # none, resolved, clarify
    due_date: str | None


def _local_date(now, timezone):
    if type(now) is not str or type(timezone) is not str:
        raise ValueError()
    moment = datetime.fromisoformat(now)
    if moment.tzinfo is None or moment.utcoffset() is None:
        raise ValueError()
    return moment.astimezone(ZoneInfo(timezone)).date()


def select(text, *, now, timezone):
    """Select only a direct single-task request in the current owner message.

    A date is grounded only when it is a single exact trailing date phrase.
    Unsupported or multiple time expressions require clarification, not an
    inferred date. The caller still independently checks owner scope and grant.
    """
    if type(text) is not str or not 1 <= len(text) <= 1000:
        return None
    if text.startswith("Create Google task from exact form "):
        return None
    try:
        _literal(text, 1000)
    except ProviderError:
        return None
    request = _REQUEST.match(text)
    if request is None or _MIXED.search(text):
        return None
    rest = text[request.end() :]
    # A quoted/implied instruction or hypothetical is not an owner request.
    if re.search(
        r"\b(?:pretend|hypothetically|example of|what would happen|quote the|say the words)\b", rest, re.I
    ):
        return None
    tail = _EXACT_TAIL.search(rest)
    if tail is None:
        return Intent("clarify", None) if _TIME.search(rest) else Intent("none", None)
    preceding = rest[: tail.start()]
    if _TIME.search(preceding) or re.search(
        r"\b(?:after|before|not|except|until|from|than)\s*$", preceding, re.I
    ):
        return Intent("clarify", None)
    token = tail["date"].lower()
    try:
        if token == "today" or token == "tomorrow":
            day = _local_date(now, timezone) + timedelta(days=token == "tomorrow")
        else:
            day = date.fromisoformat(token)
            if day.isoformat() != token:
                raise ValueError()
        return Intent("resolved", day.isoformat())
    except (ValueError, OverflowError, ZoneInfoNotFoundError):
        return Intent("clarify", None)


def _valid_intent(intent):
    if type(intent) is not Intent or intent.date_state not in {"none", "resolved", "clarify"}:
        return False
    if intent.date_state != "resolved":
        return intent.due_date is None
    try:
        return (
            type(intent.due_date) is str
            and date.fromisoformat(intent.due_date).isoformat() == intent.due_date
        )
    except ValueError:
        return False


def instruction(intent):
    """Title-only model instruction; host retains all date and reply authority."""
    if not _valid_intent(intent):
        raise ValueError("invalid draft intent")
    timing = (
        "The host could not resolve the requested timing. Return title:null."
        if intent.date_state == "clarify"
        else "The host independently sets the due date to "
        + intent.due_date
        + ". Do not include the due date in your output fields."
        if intent.date_state == "resolved"
        else "The host sets no due date. Do not infer one."
    )
    return (
        'Return only JSON containing the single key "title". '
        'For a clear task purpose, set title to a concise actionable wording suggestion (for example: {"title":"Return the library books"}). '
        "Use title:null only if the owner did not state a clear task purpose. "
        "Preserve explicit named people, objects, requested literal wording and quantities; do not add commitments, people, places, dates or facts. "
        "No task has been created, saved, submitted, queued or scheduled. No provider data or tools are available. "
        "Never select a list, supply an ID, return a date field, or write a conversational reply. The owner will select a current list and explicitly review a separate form. "
        + timing
    )


def response_schema(intent):
    if not _valid_intent(intent):
        raise ValueError("invalid draft intent")
    choices: list[dict] = []
    if intent.date_state != "clarify":
        choices.append({"type": "string", "minLength": 1, "maxLength": MAX_TITLE})
    choices.append({"type": "null"})
    return {
        "type": "object",
        "properties": {"title": {"anyOf": choices}},
        "required": ["title"],
        "additionalProperties": False,
    }


def validate_draft(intent, draft):
    """Revalidate normalized host draft with exact independent date binding."""
    if not _valid_intent(intent):
        raise ProviderError("tasks-draft-invalid")
    try:
        if draft is None:
            return None
        if intent.date_state == "clarify" or type(draft) is not dict or set(draft) != {"title", "due_date"}:
            raise ValueError()
        due = draft["due_date"]
        if due != intent.due_date or (due is not None and type(due) is not str):
            raise ValueError()
        title = _literal(draft["title"], MAX_TITLE)
        return {"title": title, "due_date": due}
    except (ProviderError, ValueError, UnicodeError):
        raise ProviderError("tasks-draft-invalid") from None


def validate(intent, value):
    """Accept only title from the model and attach the host-fixed date."""
    if not _valid_intent(intent) or type(value) is not dict or set(value) != {"title"}:
        raise ProviderError("tasks-draft-invalid")
    if value["title"] is None:
        return None
    return validate_draft(intent, {"title": value["title"], "due_date": intent.due_date})
