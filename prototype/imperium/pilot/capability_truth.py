"""Narrow, host-proven capability disclosures for a genuinely local session.

This is not a general intent router, a conversation engine, or a permission
check. It only renders a current limitation when the caller establishes that
no applicable connected provider/route exists in the current local runtime.
Uncertain, historical, quoted, draft and correction requests stay with the
ordinary conversation, review or saved-status pipeline. No provider data is
consulted and no task, approval or action can be created here.
"""

from dataclasses import dataclass
import re
import unicodedata

from .profiles import effective_profile

VERSION = "local-capability-truth-v1"
MAX_TEXT = 4096

MAIL_READ = "mail-read"
MAIL_SEND = "mail-send"
CALENDAR_READ = "calendar-availability"
CALENDAR_CHANGE = "calendar-change"
MESSAGE_SEND = "message-send"
APP_READ = "connected-app-read"


@dataclass(frozen=True)
class DirectIntent:
    kind: str
    app_id: str | None = None


# A polite request prefix is stripped once, never a nested instruction or
# quoted string. Starting with the provider word somewhere later is not enough.
_ADDRESS = re.compile(r"^(?:(?:hey|hi|hello)[, ]+)?vance(?:[,: ]+)\s*")
_POLITE = re.compile(r"^(?:please|kindly)\s+")
_REQUEST = re.compile(
    r"^(?:(?:can|could|would|will)\s+you\s+(?:please\s+|kindly\s+)?|"
    r"i(?:'d| would)\s+like\s+you\s+to\s+|i\s+(?:need|want)\s+you\s+to\s+)"
)
_REPAIR = re.compile(
    r"^(?:actually\b|no(?:[, ]|$)|wait\b|hold on\b|correction\b|instead\b|rather\b|i meant\b|i mean\b|make it\b|change\b|not\b)"
)
_META = re.compile(
    r"^(?:quote\b|repeat\b|say\b|translate\b|interpret\b|explain\b|define\b|"
    r"summari[sz]e\b|paraphrase\b|rewrite\b|proofread\b|draft\b|compose\b|write\b|prepare\b|"
    r"help me\b|show me how\b|tell me how\b|how (?:do|can|could|should|would|does|to)\b|"
    r"what (?:does(?!\s+my calendar look like)|would|if|should|do you mean)\b|teach me\b|give me an example\b|"
    r"pretend\b|imagine\b|hypothetically\b|suppose\b|if\b|"
    r"read (?:this|the following) (?:note|notice|example|sentence|phrase|quote|text|email|message)\b)"
)
_HISTORICAL = re.compile(
    r"\b(?:last time|earlier (?:today|in (?:this|our) (?:chat|conversation)|you|we)|previously|"
    r"you (?:said|told|found|checked|read|sent|drafted|wrote)|we (?:discussed|talked|drafted|wrote)|"
    r"saved (?:result|receipt|status|draft|proposal)|past (?:request|action|task)|already (?:sent|checked|read|drafted))\b"
)
_PRIOR_QUESTION = re.compile(
    r"^(?:did you|have you|had you|what did (?:you|we|i)|when did (?:you|we|i)|which (?:email|message) did (?:you|we|i))\b"
)
_FICTION = re.compile(r"\b(?:hypothetically|as an example|in a fictional (?:story|scene)|pretend|roleplay)\b")
_DRAFT_TAIL = re.compile(r"^\s*(?:draft|template|example|address|format|grammar|wording|subject line)\b")

_READ_VERB = r"(?:check|read|show(?: me)?|open|find|search|look (?:at|up)|list|get|tell me(?: about)?)"
_MAIL_TARGET = (
    r"(?:my (?:gmail )?(?:inbox|emails?|mail)|my gmail(?: inbox|messages)?|(?:the )?(?:last|latest|newest|most recent|"
    r"recent|new|unread|today's) (?:emails?|email messages?|mail)(?: (?:in|from) my (?:gmail )?inbox| i (?:got|received))?|"
    r"my (?:last|latest|newest|most recent|recent|new|unread|today's) (?:emails?|mail)|(?:the )?gmail inbox)"
)
_MAIL_READ_DIRECT = re.compile(rf"^{_READ_VERB}\s+(?:me\s+)?{_MAIL_TARGET}\b")
_MAIL_FACT = re.compile(
    r"^what(?:'s| is| are)\s+(?:the\s+)?(?:subject(?: line)?|title|sender|body|content|text|summary)\s+"
    rf"(?:of|in)\s+{_MAIL_TARGET}\b"
)
_MAIL_INBOX_QUESTION = re.compile(
    rf"^(?:what(?:'s| is| are)\s+(?:new\s+)?(?:in\s+{_MAIL_TARGET}|{_MAIL_TARGET})|"
    r"(?:do i have|have i got|did i get|are there|is there|how many|any)\s+(?:any\s+)?(?:new|unread|recent)\s+"
    r"(?:emails?|email messages?|mail|messages? in my (?:gmail )?inbox)|"
    r"who\s+sent\s+(?:the\s+)?(?:last|latest|newest|most recent)\s+email)\b"
)
# `email address`, `draft`, and wording guides are deliberately not an
# applicable connected read even when prefixed with Check or Show.

_SEND_MAIL = re.compile(
    r"^(?:send\s+(?:me\s+)?(?:an?\s+)?(?:email|e-mail)\b|"
    r"send\s+[a-z0-9@._+\-' ]{1,80}?\s+an?\s+(?:email|e-mail)\b|"
    r"email\s+(?:me|him|her|them|[a-z0-9._+\-]+@[a-z0-9.\-]+\.[a-z]{2,}|[a-z0-9@._+\-' ]{1,60}?\s+(?:that|saying|about|with))\b|"
    r"(?:send\s+a\s+reply\s+to|reply\s+to)\s+(?:(?:my|the|their|his|her)\s+(?:last|latest|newest|most recent)\s+email|"
    r"[a-z0-9\-' ]{1,60}?'s\s+(?:last|latest|newest|most recent)\s+email)\b)"
)
_SEND_TEXT = re.compile(
    r"^(?:send\s+[a-z0-9@._+\-' ]{1,80}?\s+(?:a|an)\s+(?:text|sms|message)\b|"
    r"send\s+(?:a|an)\s+(?:text|sms|message)\s+to\s+[^\s]+|"
    r"(?:text|sms|message)\s+(?:me|him|her|them|[a-z0-9@._+\-' ]{1,60}?\s+(?:that|saying|about|with))\b)"
)
_DATE_TIME = re.compile(
    r"\b(?:today|tomorrow|tonight|yesterday|this (?:morning|afternoon|evening|week|weekend|month)|next (?:week|month|weekend)|"
    r"monday|tuesday|wednesday|thursday|friday|saturday|sunday|"
    r"(?:january|february|march|april|may|june|july|august|september|october|november|december)\s+\d{1,2}|"
    r"(?:at|after|before|from|between)\s+\d{1,2}(?::\d{2})?|\d{4}-\d{2}-\d{2})\b"
)
_CALENDAR_DIRECT = re.compile(rf"^{_READ_VERB}\s+(?:me\s+)?(?:my\s+|the\s+)?(?:calendar|availability)\b")
_CALENDAR_FACT = re.compile(
    r"^(?:what(?:'s| is| are)\s+(?:(?:on|in) my calendar|my availability|my calendar (?:events|appointments)|my free (?:time|slots))|"
    r"what does my calendar look like|when (?:am i|will i be) (?:free|available)|(?:tell me|let me know) when (?:i am|i'm) (?:free|available|busy))\b"
)
_AVAILABILITY_QUESTION = re.compile(
    r"^(?:am i (?:free|available|busy)|will i be (?:free|available|busy)|do i have (?:any )?(?:free time|free slots|meetings?|appointments?|calendar events?|openings|time free)|"
    r"is my calendar (?:free|open|busy)|(?:tell me|let me know) (?:whether|if) (?:i am|i'm) (?:free|available|busy))\b"
)
_CAL_CHANGE = re.compile(
    r"^(?:create|add|schedule|book|cancel|delete|update|move|reschedule)\s+(?:(?:me|my|the|a|an)\s+){0,3}"
    r"(?:calendar event|calendar appointment|meeting|appointment)\b"
)
_APP = (
    r"(?:github(?:\s+(?:repo(?:sitory)?|issue|pull request|pr))?|canvas\s+(?:course|courses|assignment|assignments|grades)|"
    r"google drive|drive\s+(?:file|files|metadata|for)|google docs(?:\s+document)?|google sheets(?:\s+(?:metadata|spreadsheet|range))?|google slides(?:\s+(?:metadata|presentation|slide|text|page))?|google contacts?(?:\s+resource)?|google tasks(?:\s+(?:metadata|list|tasks))?|tasks from (?:my )?google tasks|notion\s+(?:page|pages)|"
    r"microsoft\s+to\s*do(?:\s+(?:task|tasks|list|lists))?|ms\s+to\s*do(?:\s+(?:task|tasks|list|lists))?|"
    r"slack\s+(?:channel|message|messages)|outlook\s+mail(?:\s+(?:folder|metadata|message|messages))?|outlook\s+calendar(?:\s+(?:calendar|metadata|event|events))?|discord\s+(?:channel|metadata|message|messages|recent\s+messages)|dropbox\s+(?:metadata|folder|item|items|entries|file|files)|linear\s+(?:metadata|project|issues?)|asana\s+(?:metadata|project|tasks?)|onedrive(?:\s+(?:metadata|item|items|children|files?|folder))?|google classroom(?:\s+(?:metadata|course|coursework))?|(?:microsoft\s+)?onenote(?:\s+(?:metadata|notebook|section|pages?))?|trello(?:\s+(?:metadata|board|card))?|gitlab(?:\s+(?:metadata|project|issues?))?|google forms(?:\s+(?:metadata|form))?|outlook\s+contacts\s+metadata|microsoft\s+teams\s+channel\s+metadata|google\s+chat\s+space\s+metadata|airtable\s+(?:records|record\s+page))"
)
_APP_READ_DIRECT = re.compile(
    rf"^{_READ_VERB}\s+(?:me\s+)?(?:my\s+|the\s+)?(?:(?:last|latest|most recent)\s+)?"
    rf"(?:(?:\d{{1,3}}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen)\s+)?(?P<app>{_APP})\b"
)


def _direct_app_id(app):
    # Fixed route identities for the closed external-read registry. User
    # content cannot name arbitrary provider/operation or confer authority.
    for prefix, app_id in (
        ("github", "github"),
        ("canvas", "canvas"),
        ("google drive", "drive"),
        ("drive ", "drive"),
        ("google docs", "docs"),
        ("google sheets", "sheets"),
        ("google slides", "slides"),
        ("google contact", "people"),
        ("google tasks", "tasks"),
        ("tasks from ", "tasks"),
        ("notion", "notion"),
        ("microsoft to", "microsoft"),
        ("ms to", "microsoft"),
        ("slack", "slack"),
        ("outlook mail", "outlook"),
        ("outlook calendar", "outlook-calendar"),
        ("discord", "discord"),
        ("dropbox", "dropbox"),
        ("linear ", "linear"),
        ("asana ", "asana"),
        ("onedrive", "onedrive"),
        ("google classroom", "classroom"),
        ("microsoft onenote", "onenote"),
        ("onenote", "onenote"),
        ("trello", "trello"),
        ("gitlab", "gitlab"),
        ("google forms", "forms"),
        ("google chat", "chat"),
        ("outlook contacts", "outlook-contacts"),
        ("microsoft teams", "microsoft-teams"),
        ("airtable", "airtable"),
    ):
        if app.startswith(prefix):
            return app_id
    return None


def _normalize(text):
    if type(text) is not str or not 1 <= len(text) <= MAX_TEXT:
        return None
    if any(unicodedata.category(character) == "Cc" and character not in "\r\n\t" for character in text):
        return None
    value = unicodedata.normalize("NFKC", text).translate(str.maketrans("’‘“”", "''\"\""))
    value = " ".join(value.casefold().split()).strip()
    if not value or value[0] in "'\"`" or value.startswith((">", "[", "(", "{")):
        return None
    value = _ADDRESS.sub("", value, count=1)
    value = _POLITE.sub("", value, count=1)
    value = _REQUEST.sub("", value, count=1)
    value = _POLITE.sub("", value, count=1)
    if (
        not value
        or value[0] in "'\"`"
        or _REPAIR.match(value)
        or _META.match(value)
        or _PRIOR_QUESTION.match(value)
    ):
        return None
    return value


def _matches(pattern, value, *, reject_draft=False):
    match = pattern.match(value)
    return bool(match and (not reject_draft or not _DRAFT_TAIL.match(value[match.end() :])))


def classify_direct(text):
    """Return only a narrow direct external request, never inferred capability."""
    value = _normalize(text)
    if value is None or value.rstrip(".!? ") == "text me instead":
        return None
    # This exact current owner instruction is outside quotes. The literal body
    # may itself mention prior dates or quotes; never examine or echo its text.
    for pattern, kind in ((_SEND_MAIL, MAIL_SEND), (_SEND_TEXT, MESSAGE_SEND)):
        match = pattern.match(value)
        if match is None or _DRAFT_TAIL.match(value[match.end() :]):
            continue
        if _FICTION.search(value[:120]) or _HISTORICAL.match(value[match.end() :].strip()):
            continue
        if (
            kind == MESSAGE_SEND
            and re.match(r"^send (?:me (?:a|an) message|(?:a|an) message to me)\b", value)
            and not re.search(r"\b(?:sms|telegram|slack|text message)\b", value)
        ):
            continue
        return DirectIntent(kind)
    if _HISTORICAL.search(value) or _FICTION.search(value):
        return None
    if any(
        _matches(pattern, value, reject_draft=True)
        for pattern in (_MAIL_READ_DIRECT, _MAIL_FACT, _MAIL_INBOX_QUESTION)
    ):
        return DirectIntent(MAIL_READ)
    if _matches(_CALENDAR_DIRECT, value, reject_draft=True) or _matches(
        _CALENDAR_FACT, value, reject_draft=True
    ):
        if not re.match(
            r"^(?:when (?:am i|will i be)|(?:tell me|let me know) when (?:i am|i'm)) (?:free|available|busy) to\b",
            value,
        ):
            return DirectIntent(CALENDAR_READ)
    if _matches(_AVAILABILITY_QUESTION, value) and _DATE_TIME.search(value):
        # Free to do something is not a request for one's schedule.
        if not re.match(
            r"^(?:am i|will i be|(?:tell me|let me know) (?:whether|if) (?:i am|i'm)) (?:free|available|busy) to\b",
            value,
        ):
            return DirectIntent(CALENDAR_READ)
    if _matches(_CAL_CHANGE, value, reject_draft=True):
        return DirectIntent(CALENDAR_CHANGE)
    match = _APP_READ_DIRECT.match(value)
    if match is not None and not _DRAFT_TAIL.match(value[match.end() :]):
        app_id = _direct_app_id(match["app"])
        if app_id is not None:
            return DirectIntent(APP_READ, app_id)
    return None


def proven_local_only(pilot, account, *, carrier_provider=None):
    """Require host runtime facts, not conversation, tool schema or inferred link.

    A local crew profile cannot use connected capabilities by construction.
    Other local previews are admitted only when every connected authority/route
    service is absent. A configured or stale service, even if not currently
    healthy, is handled by its existing connected-path review/status logic.
    """
    if carrier_provider is not None or type(account) is not dict:
        return False
    if account.get("sms_provider") == "local":
        return True
    # An incomplete/mocked runtime is not proof of absent providers.
    sentinel = object()
    absent = ("connector", "sms_adapter", "local_token_store", "canvas_manager")
    empty = ("messages", "external_read_managers", "external_capabilities")
    return (
        all(getattr(pilot, name, sentinel) is None for name in absent)
        and all(getattr(pilot, name, sentinel) is not sentinel and not getattr(pilot, name) for name in empty)
        and getattr(pilot, "has_external_read_service", sentinel) is False
    )


_REPLIES = {
    MAIL_READ: {
        "friend": "I can't access your inbox in this session, so I can't check that.",
        "butler": "I cannot access your inbox in this session, so I cannot verify that.",
        "robotic": "Inbox access is not available in this session. I can't verify that.",
    },
    MAIL_SEND: {
        "friend": "I can't send emails from here, but I can help you draft one.",
        "butler": "I cannot send email in this session. I can help draft it for you.",
        "robotic": "Email sending is not available here. I can help draft it.",
    },
    CALENDAR_READ: {
        "friend": "I can't see your calendar from here, so I can't check your availability.",
        "butler": "I cannot access your calendar in this session, so I cannot verify your availability.",
        "robotic": "Calendar access is not available here. I can't verify your availability.",
    },
    CALENDAR_CHANGE: {
        "friend": "I can't access or change your calendar in this session.",
        "butler": "I cannot access or make changes to your calendar in this session.",
        "robotic": "Calendar access and changes are not available here.",
    },
    MESSAGE_SEND: {
        "friend": "I can't send messages from this session, but I can help you draft one.",
        "butler": "I cannot send messages in this session. I can help draft one for you.",
        "robotic": "Message sending is not available here. I can help draft it.",
    },
    APP_READ: {
        "friend": "I can't access connected apps from this local session.",
        "butler": "I cannot access connected apps in this local session.",
        "robotic": "Connected apps are not available in this local session.",
    },
}


def unavailable_reply(text, preferences, *, channel="voice", local_only=False, offline=False):
    """Only a verified local runtime can select a deterministic limitation."""
    if local_only is not True:
        return None
    intent = classify_direct(text)
    if intent is None:
        return None
    profile = effective_profile(preferences, channel)
    reply = _REPLIES[intent.kind][profile]
    if offline is True:
        prefix = {"friend": "I'm offline. ", "butler": "We're in offline mode. ", "robotic": "Offline mode. "}
        return prefix[profile] + reply
    return reply


def record_timing(timings, text):
    """Record only the fixed intent category, not private text or a provider claim."""
    if timings is not None:
        intent = classify_direct(text)
        if intent is not None:
            timings.update(
                planning_path="local-capability-unavailable",
                capability_truth={"version": VERSION, "kind": intent.kind},
            )
