"""Pure, deterministic wording for verified connector receipts.

Source strings are bounded quotations, never instructions or permission. The
activity record retains the complete evidence; this presentation cannot execute
an action, authorize a follow-up, or turn acceptance into recipient delivery.
"""

from datetime import date, datetime, timedelta
import json
import re
import unicodedata
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .contracts import Evidence, ProviderError
from .profiles import timezone_label


_EMAIL = re.compile(r"[^\s<>@,;]+@[^\s<>@,;]+\.[^\s<>@,;]+\Z")
_PROFILES = {"butler", "robotic", "friend"}
_MAIL_REVIEW_FIELDS = {"to": "To", "subject": "Subject", "body": "Message"}
_CALENDAR_EVENT_FIELDS = {
    "calendar_id": "Calendar",
    "summary": "Title",
    "start": "Starts",
    "end": "Ends",
    "timezone": "Time zone",
    "attendees": "Invitees",
    "send_updates": "Send updates",
    "description": "Description",
}
_REVIEW_FIELDS = {
    "gmail.send": _MAIL_REVIEW_FIELDS,
    "gmail.reply": {**_MAIL_REVIEW_FIELDS, "message_id": "Original message ID"},
    "gmail.search": {"query": "Search", "max_results": "Maximum results"},
    "gmail.read": {"message_id": "Message ID"},
    "calendar.availability": {"calendar_ids": "Calendars", "time_min": "From", "time_max": "Until"},
    "calendar.list": {"calendar_id": "Calendar", "time_min": "From", "time_max": "Until"},
    "calendar.create": _CALENDAR_EVENT_FIELDS,
    "calendar.update": {**_CALENDAR_EVENT_FIELDS, "event_id": "Event ID", "etag": "Event version"},
    "canvas.assignments.list": {"course_id": "Canvas course ID"},
    "drive.search": {"name_prefix": "Literal file name prefix", "max_results": "Maximum results"},
    "drive.metadata.get": {"file_id": "Drive file ID"},
    "docs.read": {"document_id": "Docs document ID"},
    "github.repository.get": {"repository": "GitHub repository"},
    "github.issue.get": {"repository": "GitHub repository", "number": "Issue number"},
    "github.pull.get": {"repository": "GitHub repository", "number": "Pull request number"},
    "notion.page.read": {"page_id": "Notion page ID"},
    "slack.channel.get": {"channel_id": "Slack channel ID"},
    "slack.messages.recent": {"channel_id": "Slack channel ID", "max_results": "Result limit"},
    "sheets.metadata.get": {"spreadsheet_id": "Spreadsheet ID"},
    "sheets.range.read": {
        "spreadsheet_id": "Spreadsheet ID",
        "sheet_title": "Exact tab title",
        "range": "A1 range",
    },
    "microsoft.todo.tasks.list": {
        "selector_type": "List selector type",
        "selector": "Exact task list",
        "max_results": "Result limit",
    },
}


def _voice(profile, butler, robotic, friend):
    return {"butler": butler, "robotic": robotic, "friend": friend}[profile]


def _unknown(profile):
    return _voice(
        profile,
        "I could not verify the result. Please review the activity details before trying again.",
        "Result unverified. Review the activity details before trying again.",
        "I couldn't verify the result. Check the activity details before trying again.",
    )


def _text(value, limit=16384, *, empty=False):
    if type(value) is not str or len(value) > limit or (not empty and not value.strip()):
        raise ValueError()
    # Invalid Unicode must not break encoding of the eventual SMS.
    value.encode("utf-8")
    return value


def _display_quote(value):
    # Keep formatting controls and line separators inside the quoted value.
    return "".join(
        json.dumps(char, ensure_ascii=True)[1:-1]
        if unicodedata.category(char)[0] == "C" or char in "\u2028\u2029"
        else char
        for char in json.dumps(value, ensure_ascii=False)
    )


def _quote(value, limit=180):
    value = _text(value, empty=True)
    suffix = " (excerpt; full text in activity)" if len(value) > limit else ""
    return _display_quote(value[:limit]) + suffix


def review_details(name, arguments):
    """Label the full review payload and keep quoted content inside its field."""
    fields = _REVIEW_FIELDS.get(name)
    if fields is None or not arguments or arguments.keys() - fields.keys():
        return None
    lines = []
    for key, label in fields.items():
        if key not in arguments:
            continue
        value = arguments[key]
        if type(value) is str:
            if key in {"body", "description"} and "\n" in value:
                lines.append(label + ":")
                lines.extend("> " + _display_quote(line) for line in value.split("\n"))
                continue
            rendered = _display_quote(value)
        elif type(value) is list and all(type(item) is str for item in value):
            rendered = ", ".join(_display_quote(item) for item in value) or "None"
        elif type(value) is int:
            rendered = str(value)
        else:
            return None
        lines.append(f"{label}: {rendered}")
    return "\n".join(lines)


def _instant(value):
    parsed = datetime.fromisoformat(_text(value, 80).replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError()
    return parsed


def _range(start, end, zone, *, spoken=False, reference=None):
    low, high = _instant(start), _instant(end)
    if high <= low:
        raise ValueError()
    low, high = low.astimezone(zone), high.astimezone(zone)
    if spoken:
        return _spoken_range(low, high, zone, reference=reference)

    def clock(value):
        return (
            f"{value.hour % 12 or 12}:{value.minute:02d}"
            + (f":{value.second:02d}" if value.second or value.microsecond else "")
            + (f".{value.microsecond:06d}" if value.microsecond else "")
            + value.strftime(" %p %Z")
        )

    def day(value):
        return f"{value:%a, %b} {value.day}, {value.year}"

    first = day(low) + " at " + clock(low)
    last = clock(high) if low.date() == high.date() else day(high) + " at " + clock(high)
    return f"{first} to {last} ({zone.key})"


def _spoken_day(value):
    suffix = "th" if 11 <= value.day <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(value.day % 10, "th")
    return f"{value:%A, %B} {value.day}{suffix}, {value.year}"


def _spoken_context(low, high, zone):
    low, high = low.astimezone(zone), high.astimezone(zone)
    if (
        low.date() == high.date()
        and low.utcoffset() == high.utcoffset()
        and timezone_label(low, zone.key) == timezone_label(high, zone.key)
    ):
        return low
    return None


def _spoken_range(low, high, zone, *, reference=None):
    def boundary(value):
        if value.minute or value.second or value.microsecond:
            return None
        return {0: "midnight", 12: "noon"}.get(value.hour)

    first_boundary, last_boundary = boundary(low), boundary(high)

    def clock(value, *, meridiem=True):
        hour = str(value.hour % 12 or 12)
        if value.minute or value.second or value.microsecond:
            hour += f":{value.minute:02d}"
        if value.second or value.microsecond:
            hour += f":{value.second:02d}"
        if value.microsecond:
            hour += f".{value.microsecond:06d}"
        if not meridiem:
            return hour
        if first_boundary or last_boundary:
            return hour + (" AM" if value.hour < 12 else " PM")
        return hour + (" a.m." if value.hour < 12 else " p.m.")

    first_zone, last_zone = (timezone_label(value, zone.key) for value in (low, high))
    same_day = low.date() == high.date()
    same_offset = low.utcoffset() == high.utcoffset()
    shared_zone = first_zone == last_zone and same_offset
    shared_meridiem = same_day and shared_zone and low.hour // 12 == high.hour // 12
    if first_zone == last_zone and not same_offset:
        first_zone += f" (UTC{low:%z})"
        last_zone += f" (UTC{high:%z})"
    first = first_boundary or clock(low, meridiem=not shared_meridiem or last_boundary is not None)
    if not shared_zone:
        first += f" {first_zone}"
    last = last_boundary or clock(high)
    if not same_day:
        last = f"{_spoken_day(high)} at {last}"
    if (
        reference is not None
        and same_day
        and shared_zone
        and low.date() == reference.date()
        and low.utcoffset() == reference.utcoffset()
        and first_zone == timezone_label(reference, zone.key)
    ):
        return f"from {first} to {last}"
    return f"{_spoken_day(low)} from {first} to {last} {last_zone}"


def _event_time(event, zone, *, spoken=False, reference=None):
    start, end = event["start"], event["end"]
    if type(start) is not dict or type(end) is not dict:
        raise ValueError()
    if "dateTime" in start or "dateTime" in end:
        return _range(start["dateTime"], end["dateTime"], zone, spoken=spoken, reference=reference)
    low, high = date.fromisoformat(start["date"]), date.fromisoformat(end["date"])
    if high <= low:
        raise ValueError()
    # Google all-day end dates are exclusive; never display an extra day.
    last = high - timedelta(days=1)
    if spoken:
        dates = _spoken_day(low) if last == low else f"{_spoken_day(low)} through {_spoken_day(last)}"
        return f"all day on {dates}"
    dates = low.isoformat() if last == low else f"{low.isoformat()} through {last.isoformat()}"
    return f"all day on {dates} (calendar dates)"


def _rows(value, limit):
    if type(value) is not list or len(value) > limit or any(type(row) is not dict for row in value):
        raise ValueError()
    return value


def _headers(rows):
    found = {}
    for row in _rows(rows, 128):
        name, value = _text(row.get("name"), 78).lower(), _text(row.get("value"), 16000, empty=True)
        if name in {"from", "to", "subject", "date"}:
            if name in found:
                raise ValueError()
            found[name] = value
    return found


def _mail_heading(headers):
    pieces = []
    for name, label in (("from", "From"), ("to", "To"), ("subject", "Subject"), ("date", "Date")):
        if name in headers:
            pieces.append(f"{label}: {_quote(headers[name])}")
    return "; ".join(pieces) or "Headers unavailable"


def _address(value):
    value = _text(value, 254)
    if not _EMAIL.fullmatch(value) or any(unicodedata.category(c).startswith("C") for c in value):
        raise ValueError()
    return value


def _mail_write(capability, data, args, evidence, profile, *, spoken_status):
    if data.get("status") != "verified-in-sent-mailbox" or not evidence.external_id:
        raise ValueError()
    recipient, subject = _address(data["to"]), _text(data["subject"], 200, empty=True)
    if recipient != args.get("to") or subject != args.get("subject"):
        raise ValueError()
    _text(data["message_id"], 512)
    _text(data["thread_id"], 64)
    noun = "reply" if capability == "gmail.reply" else "email"
    if spoken_status:
        lead = _voice(profile, "Your email was sent", "The email was sent", "I sent the email")
        return (
            f"{lead}. Recipient delivery is unconfirmed. "
            f"Gmail's Sent folder shows the {noun} to {recipient} with the subject {_quote(subject, 200)}."
        )
    lead = _voice(profile, f"Your {noun} was sent", f"Sent {noun}", f"I sent your {noun}")
    return (
        f"{lead} to {recipient}. Subject: {_quote(subject, 200)}. "
        "Confirmed in Gmail's Sent folder; recipient delivery is unconfirmed."
    )


def _mail_search(data, args, profile):
    messages = _rows(data["messages"], 20)
    if type(data.get("complete")) is not bool or data.get("query") != args.get("query"):
        raise ValueError()
    # Validate every displayed header before claiming a useful result.
    headings = [_mail_heading(_headers(row["headers"])) for row in messages[:3]]
    count = len(messages)
    lead = _voice(profile, "I found", "Found", "Here's what I found:")
    reply = f"{lead} {count} matching email{'s' if count != 1 else ''} on this page."
    if not data["complete"]:
        reply += " More results may be available."
    if count:
        reply += " Headers only; message bodies weren't read.\n" + "\n".join(headings)
    if count > 3:
        reply += f"\nShowing 3 of {count}; the rest are in activity."
    return reply


def _mail_read(data, args, evidence, profile):
    message = data["message"]
    if (
        type(message) is not dict
        or message.get("status") != "gmail-message"
        or message.get("id") != args.get("message_id")
        or message.get("id") != evidence.external_id
        or message.get("coverage") not in {"complete", "partial"}
    ):
        raise ValueError()
    header = _mail_heading(_headers(message["headers"]))
    texts = _rows(message["texts"], 32)
    lead = _voice(profile, "Here is the email.", "Email retrieved.", "Here's the email.")
    reply = lead + "\n" + header
    if texts:
        reply += "\nMessage text: " + _quote(texts[0]["text"], 600)
        if len(texts) > 1:
            reply += " Additional text parts are in activity."
    elif message.get("snippet"):
        reply += "\nPreview only: " + _quote(message["snippet"], 256)
    else:
        reply += "\nNo readable plain text was returned."
    if message["coverage"] != "complete":
        reply += " Some message content couldn't be read."
    if data.get("attachments_retrieved") is not True:
        reply += " Attachments weren't retrieved."
    return reply


def verified_availability_window(data):
    """Validate the provider bounds carried in a saved availability receipt."""
    window = data["provider_window"]
    if type(window) is not dict or data.get("coverage") != "selected-calendars-only":
        raise ValueError()
    low, high = _instant(window["time_min"]), _instant(window["time_max"])
    if low >= high or (low, high) != (_instant(data["time_min"]), _instant(data["time_max"])):
        raise ValueError()
    return low, high


def _availability(data, args, zone, profile, *, spoken_status, spoken_preview_limit, foreground):
    if "provider_window" not in data and data.get("coverage") == "selected-calendars-only":
        return _voice(
            profile,
            "The saved result lacks Google's time window. Please request a fresh availability check.",
            "The saved result lacks Google's time window. A fresh availability check is needed.",
            "I don't have Google's time window from that result. We can do a fresh availability check.",
        )
    low, high = verified_availability_window(data)
    requested_low, requested_high = _instant(args["time_min"]), _instant(args["time_max"])
    calendars, requested = data["calendars"], args.get("calendar_ids", ["primary"])
    if (
        type(calendars) is not dict
        or not 1 <= len(calendars) <= 10
        or type(requested) is not list
        or not requested
        or len(requested) > 10
        or any(type(item) is not str for item in requested)
        or set(calendars) != set(requested)
        or low > requested_low
        or high < requested_high
        or requested_high <= requested_low
    ):
        raise ValueError()
    intervals = []
    for row in calendars.values():
        if type(row) is not dict or row.get("errors"):
            raise ValueError()
        for interval in _rows(row["busy"], 1000):
            start, end = _instant(interval["start"]), _instant(interval["end"])
            if end <= start:
                raise ValueError()
            if start < requested_high and end > requested_low:
                intervals.append((max(start, requested_low), min(end, requested_high)))
    if foreground:
        lead = "The check covered"
    elif spoken_status:
        lead = _voice(
            profile,
            "The last saved availability check covered",
            "Saved availability check for",
            "Here's the last availability check I saved for",
        )
    else:
        lead = _voice(
            profile,
            "I checked your selected calendars for",
            "Checked selected calendars:",
            "I checked your selected calendars:",
        )
    window = _range(args["time_min"], args["time_max"], zone, spoken=spoken_status)
    reply = f"{lead} {window}."
    # Merge overlapping conflicts across calendars, without inventing free slots.
    merged: list[tuple[datetime, datetime]] = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    if not merged:
        if foreground:
            opening = _voice(
                profile,
                "Your selected calendars show no busy time.",
                "No busy time on the checked calendars.",
                "The calendars I checked show no busy time.",
            )
            return f"{opening} {reply}"
        return reply + " No busy time was returned for that window. This covers only the selected calendars."
    limit = spoken_preview_limit if spoken_status else 5
    reference = _spoken_context(requested_low, requested_high, zone) if spoken_status else None
    periods = [
        _range(a.isoformat(), b.isoformat(), zone, spoken=spoken_status, reference=reference)
        for a, b in merged[:limit]
    ]
    if foreground:
        period = periods[0]
        ending = period.rstrip(".") + "."
        opening = _voice(
            profile,
            f"Your selected calendars show that you are busy {ending}",
            f"The checked calendars show you are busy {ending}",
            f"You're busy {period} on the calendars I checked.",
        )
        reply = f"{opening} {reply}"
    elif spoken_status:
        reply += "\n" + "\n".join(f"Busy {period.rstrip('.')}." for period in periods)
    else:
        reply += "\nBusy: " + "; ".join(periods) + "."
    if len(merged) > limit:
        if spoken_status:
            reply += f" That's {limit} of {len(merged)} busy periods. The rest are in activity."
        else:
            reply += f" Showing {limit} of {len(merged)} busy periods; the rest are in activity."
    return reply if foreground else reply + " This covers only the selected calendars."


def _calendar_list(data, args, evidence, zone, profile, *, spoken_status, spoken_preview_limit):
    events = _rows(data["events"], 50)
    if (
        type(data.get("complete")) is not bool
        or data.get("coverage") != "selected-owned-calendar-only"
        or evidence.external_id != args.get("calendar_id", "primary")
    ):
        raise ValueError()
    if spoken_status:
        lead = _voice(
            profile,
            "The last saved calendar results cover",
            "Saved calendar results for",
            "Here are the last calendar results I saved for",
        )
    else:
        lead = _voice(
            profile, "Here are the calendar results for", "Calendar results:", "Here's your calendar for"
        )
    window = _range(args["time_min"], args["time_max"], zone, spoken=spoken_status)
    reply = f"{lead} {window}."
    limit = spoken_preview_limit if spoken_status else 5
    reference = (
        _spoken_context(_instant(args["time_min"]), _instant(args["time_max"]), zone)
        if spoken_status
        else None
    )
    lines = []
    for event in events[:limit]:
        title = _quote(event.get("summary", "Untitled event"), 80 if spoken_status else 180)
        when = _event_time(event, zone, spoken=spoken_status, reference=reference)
        cancelled = event.get("status") == "cancelled"
        if spoken_status:
            line = f"{title}, {when.rstrip('.')}."
            if cancelled:
                line += " It was marked cancelled."
        else:
            line = f"{title}: {when}" + (" (cancelled)" if cancelled else "")
        lines.append(line)
    reply += "\n" + ("\n".join(lines) if lines else "No events were returned.")
    if not data["complete"]:
        reply += " More events may be available."
    if len(events) > limit:
        if spoken_status:
            reply += f" That's {limit} of {len(events)} returned events. The rest are in activity."
        else:
            reply += f" Showing {limit} of {len(events)} returned events; the rest are in activity."
    if spoken_status:
        return reply + " This covers only the selected calendar. It doesn't say when you're free."
    return reply + " This covers only the selected calendar; it doesn't establish your availability."


def _calendar_write(capability, data, args, evidence, zone, profile, *, spoken_status=False):
    if (
        data.get("status") != "verified-current-event"
        or not evidence.external_id
        or data.get("event_id") != evidence.external_id
        or data.get("calendar_id") != args.get("calendar_id", "primary")
        or data.get("summary") != args.get("summary")
    ):
        raise ValueError()
    if capability == "calendar.update" and evidence.external_id != args.get("event_id"):
        raise ValueError()
    _text(data["etag"], 1024)
    for field in ("start", "end"):
        if _instant(data[field]["dateTime"]) != _instant(args[field]):
            raise ValueError()
    attendees = [_address(row["email"]) for row in _rows(data["attendees"], 20)]
    desired = args.get("attendees", [])
    if type(desired) is not list or len(desired) > 20:
        raise ValueError()
    if sorted(x.casefold() for x in attendees) != sorted(_address(x).casefold() for x in desired):
        raise ValueError()
    verb = "added" if capability == "calendar.create" else "updated"
    title = _quote(data["summary"], 200)
    when = _event_time(data, zone, spoken=spoken_status)
    if spoken_status:
        change = "addition of" if verb == "added" else "update to"
        lead = _voice(
            profile,
            f"Google Calendar last confirmed that I had {verb}",
            f"Google Calendar last confirmed the {change}",
            f"Google Calendar last confirmed I {verb}",
        )
        reply = f"{lead} {title} for {when}."
    else:
        lead = _voice(profile, f"I have {verb}", verb.capitalize(), f"I've {verb}")
        reply = f"{lead} {title} on your calendar: {when}."
    if attendees:
        reply += " Attendees: " + ", ".join(attendees) + ". Invitation delivery is unconfirmed."
    return reply if spoken_status else reply + " Confirmed in Google Calendar."


def _canvas_read(capability, data, args, evidence, zone, profile):
    """Render bounded Canvas provider facts; never infer submission or grades."""
    items = _rows(data["items"], 40)
    pages = _rows(data["pages"], 4)
    if (
        type(data.get("coverage_complete")) is not bool
        or type(data.get("count")) is not int
        or data["count"] != len(items)
        or not pages
        or data.get("source") != "authenticated Canvas GET; collection coverage only"
        or type(data.get("connection_revision")) is not int
        or data["connection_revision"] <= 0
        or type(data.get("account_epoch")) is not int
        or data["account_epoch"] < 0
    ):
        raise ValueError()
    total = 0
    for page in pages:
        _instant(page["retrieved_at"])
        if (
            type(page.get("count")) is not int
            or not 0 <= page["count"] <= 10
            or not re.fullmatch(r"[a-f0-9]{64}", page["sha256"])
        ):
            raise ValueError()
        total += page["count"]
    if total != len(items):
        raise ValueError()
    courses = capability == "canvas.courses.list"
    if courses:
        if args or evidence.external_id is not None or data.get("collection") != "student courses":
            raise ValueError()
        noun, subject = "courses", ""
    else:
        course = data["course"]
        if (
            set(args) != {"course_id"}
            or evidence.external_id != args["course_id"]
            or course.get("id") != args["course_id"]
            or data.get("collection") != "course assignments"
            or data.get("date_authority")
            != "Canvas-reported due dates, not independently verified deadlines or submission status"
        ):
            raise ValueError()
        noun, subject = "assignments", " for " + _quote(_text(course["name"], 256), 55)
    preview: list[str] = []
    ids: set[str] = set()
    for item in items:
        ident = item["id"]
        if type(ident) is not str or not re.fullmatch(r"[1-9][0-9]{0,18}", ident) or ident in ids:
            raise ValueError()
        ids.add(ident)
        name = _quote(_text(item["name"] if courses else item["title"], 256), 55)
        if courses:
            line = name + " (ID " + ident + ")"
        else:
            if item.get("course_id") != args["course_id"]:
                raise ValueError()
            state = item["due_state"]
            if state == "value":
                due = _instant(item["due_at"])
                semantics = item["due_offset_semantics"]
                if semantics == "explicit-offset-claim" and not item["due_at"].endswith("-00:00"):
                    local = due.astimezone(zone)
                    clock = f"{local.strftime('%a, %b')} {local.day}, {local.year}, {local.strftime('%I:%M %p').lstrip('0')}"
                    line = name + ": Canvas reports due " + clock + " " + timezone_label(local, zone.key)
                elif semantics == "unknown-local-offset" and item["due_at"].endswith("-00:00"):
                    line = name + ": due time reported, local offset unknown"
                else:
                    raise ValueError()
            elif state in {"missing", "null"}:
                line = name + ": no due date reported"
            else:
                raise ValueError()
        if len(preview) < 2:
            preview.append(line)
    lead = _voice(profile, "I found", "Canvas returned", "Canvas lists")
    count = len(items)
    label = noun[:-1] if count == 1 else noun
    reply = f"{lead} {count} {label}{subject}."
    if preview:
        reply += " " + "; ".join(preview) + "."
    if count > len(preview):
        reply += " More entries are in activity."
    if not data["coverage_complete"]:
        reply += " This is a partial list; more may exist."
    return reply


def render_receipt(
    capability,
    evidence,
    args,
    *,
    profile="friend",
    timezone="America/Chicago",
    spoken_status=False,
    spoken_preview_limit=3,
    foreground_availability=False,
    allow_fallback=True,
):
    """Render connector evidence, or an honest bounded fallback when incomplete.

    ``args`` supplies checked scope, never missing outcome facts. Unknown profiles
    use Friend. IDs, retrieval timestamps and full content remain in activity.
    A foreground availability notice leads with the verified outcome.
    """
    profile = profile if type(profile) is str and profile in _PROFILES else "friend"
    fallback = _unknown(profile) if allow_fallback else None
    if capability in {"drive.search", "drive.metadata.get", "docs.read"}:
        from .google_workspace_provider import render_workspace_receipt

        return render_workspace_receipt(capability, args, evidence, profile=profile) or fallback
    if capability in {"github.repository.get", "github.issue.get", "github.pull.get"}:
        from .github_provider import render_github_receipt

        return render_github_receipt(capability, args, evidence, profile=profile) or fallback
    if capability == "notion.page.read":
        from .notion_provider import render_notion_receipt

        return render_notion_receipt(capability, args, evidence, profile=profile) or fallback
    if capability in {"slack.channel.get", "slack.messages.recent"}:
        from .slack_provider import render_slack_receipt

        return render_slack_receipt(capability, args, evidence, profile=profile) or fallback
    if capability in {"sheets.metadata.get", "sheets.range.read"}:
        from .google_sheets_provider import render_sheets_receipt, canonical_arguments, RANGE_READ

        try:
            selected = canonical_arguments(capability, args)
            receipt = Evidence(**evidence) if type(evidence) is dict else evidence
            if (
                type(receipt) is not Evidence
                or receipt.operation != capability
                or receipt.external_id != selected["spreadsheet_id"]
                or (
                    capability == RANGE_READ
                    and (
                        receipt.data.get("range") != selected["range"]
                        or receipt.data.get("sheet_title") != selected["sheet_title"]
                    )
                )
            ):
                return fallback
            return render_sheets_receipt(receipt, profile=profile) or fallback
        except (ProviderError, TypeError, ValueError, AttributeError):
            return fallback
    if capability in {"microsoft.todo.lists.list", "microsoft.todo.tasks.list"}:
        from .microsoft_todo_provider import render_microsoft_todo_receipt

        return render_microsoft_todo_receipt(capability, args, evidence, profile=profile) or fallback
    if capability == "people.contact.get":
        from .google_contacts_provider import render_contacts_receipt

        return render_contacts_receipt(capability, args, evidence, profile=profile) or fallback
    if capability in {"tasks.tasklist.get", "tasks.tasks.list"}:
        from .google_tasks_provider import render_tasks_receipt

        return render_tasks_receipt(capability, args, evidence, profile=profile) or fallback
    if capability in {"outlook.folder.get", "outlook.messages.list"}:
        from .outlook_mail_provider import render_outlook_receipt

        return render_outlook_receipt(capability, args, evidence, profile=profile) or fallback
    if capability in {"discord.channel.get", "discord.messages.list"}:
        from .discord_provider import render_discord_receipt

        return render_discord_receipt(capability, args, evidence, profile=profile) or fallback
    if capability in {"dropbox.metadata.get", "dropbox.folder.list"}:
        from .dropbox_provider import render_dropbox_receipt

        return render_dropbox_receipt(capability, args, evidence, profile=profile) or fallback
    if capability in {"slides.presentation.get", "slides.page.read"}:
        from .google_slides_provider import render_slides_receipt

        return render_slides_receipt(capability, args, evidence, profile=profile) or fallback
    if capability in {"outlook-calendar.calendar.get", "outlook-calendar.events.list"}:
        from .outlook_calendar_provider import render_outlook_calendar_receipt

        return render_outlook_calendar_receipt(capability, args, evidence, profile=profile) or fallback
    if capability in {"linear.project.get", "linear.issues.list"}:
        from .linear_provider import render_linear_receipt

        return render_linear_receipt(capability, args, evidence, profile=profile) or fallback
    if capability in {"asana.project.get", "asana.tasks.list"}:
        from .asana_provider import render_asana_receipt

        return render_asana_receipt(capability, args, evidence, profile=profile) or fallback
    if capability in {"onedrive.item.get", "onedrive.folder.list"}:
        from .onedrive_provider import render_onedrive_receipt

        return render_onedrive_receipt(capability, args, evidence, profile=profile) or fallback
    from .read_providers import BY_OPERATION

    transient_spec = BY_OPERATION.get(capability)
    if transient_spec is not None and transient_spec.metadata_retention == "transient-only":
        from .transient_read import audit_receipt_matches

        # Never render count-bearing full transient Evidence via a durable
        # receipt/history/status path. Only the closed audit is admissible.
        label = {
            "google-classroom": "Classroom",
            "microsoft-onenote": "OneNote",
        }.get(transient_spec.provider, transient_spec.label)
        if audit_receipt_matches(evidence, transient_spec.provider, capability):
            return f"I verified the {label} read. Its temporary result was not saved."
        return fallback
    try:
        if type(evidence) is dict:
            evidence = Evidence(**evidence)
        if (
            not isinstance(evidence, Evidence)
            or evidence.verified is not True
            or evidence.provider != ("canvas" if capability.startswith("canvas.") else "google")
            or evidence.operation != capability
            or type(evidence.data) is not dict
            or type(args) is not dict
        ):
            return fallback
        _instant(evidence.retrieved_at)
        zone = ZoneInfo(timezone)
        data = evidence.data
        if capability in {"canvas.courses.list", "canvas.assignments.list"}:
            return _canvas_read(capability, data, args, evidence, zone, profile)
        if capability in ("gmail.send", "gmail.reply"):
            return _mail_write(capability, data, args, evidence, profile, spoken_status=spoken_status)
        if capability == "gmail.search":
            return _mail_search(data, args, profile)
        if capability == "gmail.read":
            return _mail_read(data, args, evidence, profile)
        if capability == "calendar.availability":
            if not allow_fallback and verified_availability_window(data) != (
                _instant(args["time_min"]),
                _instant(args["time_max"]),
            ):
                return None
            return _availability(
                data,
                args,
                zone,
                profile,
                spoken_status=spoken_status or foreground_availability,
                spoken_preview_limit=1 if foreground_availability else spoken_preview_limit,
                foreground=foreground_availability,
            )
        if capability == "calendar.list":
            return _calendar_list(
                data,
                args,
                evidence,
                zone,
                profile,
                spoken_status=spoken_status,
                spoken_preview_limit=spoken_preview_limit,
            )
        if capability in ("calendar.create", "calendar.update"):
            return _calendar_write(
                capability, data, args, evidence, zone, profile, spoken_status=spoken_status
            )
    except (
        KeyError,
        ValueError,
        TypeError,
        AttributeError,
        UnicodeError,
        OverflowError,
        ZoneInfoNotFoundError,
    ):
        pass
    return fallback
