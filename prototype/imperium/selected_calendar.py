"""Validate one caller-supplied .ics snapshot. Nothing here opens a path.

validate_calendar_upload(filename, chunks, human_selected) returns a frozen
SelectedCalendar or raises SelectedCalendarFault. human_selected must be the
boolean True. That flag is the caller's UI assertion. It is not authentication,
enrollment, or proof that a person reviewed the bytes. The filename is a
basename label, not a path or a feed that was opened.

filename is an exact str of at most 120 UTF-8 bytes. It must end in .ics,
case-insensitively, with a non-empty stem. Slash, backslash, and control
characters are filename. A longer UTF-8 name is filename-bound. .txt and .md
are filename.

chunks is an exact list of 1 to 16 exact str values. Each value encodes to at
most 1024 UTF-8 bytes, so the cap is not a code-point count. The joined
document is at most 16384 UTF-8 bytes, contains no NUL, and decodes as strict
UTF-8. An empty chunk, the wrong object type, or the wrong count is chunks.
A byte cap is chunks-bound. A surrogate is encoding.
These checks do not read a file or use the network.

The joined bytes are then passed to ics_candidates. A calendar-refused result
raises SelectedCalendarFault with reason calendar- plus that parser reason
(calendar-encoding, calendar-bounds, calendar-framing, calendar-nesting, or
calendar-calendar). The exception message is only the reason. No record and
no component prefix is returned. Partial coverage is allowed. content stays
the original joined bytes, including folds. parsed is a detached copy of the
parser result. This record does not set role, signup, or applicability.

SelectedCalendar fields are filename, content, sha256, origin, and parsed.
origin is the selected-calendar label below. It is not the selected-text origin.
"""

from __future__ import annotations

from dataclasses import dataclass
import copy
import hashlib
import unicodedata

from .calendar_candidates import ics_candidates


_NAME_CAP = 120
_CHUNK_CAP = 1024
_TOTAL_CAP = 16384
_CHUNK_COUNT = 16
_SUPPLIED = frozenset({
    "consent", "filename", "filename-bound", "chunks", "chunks-bound", "encoding",
})
_PARSER = frozenset({"encoding", "bounds", "framing", "nesting", "calendar"})
_REASONS = _SUPPLIED | frozenset("calendar-" + reason for reason in _PARSER)
_ORIGIN = (
    "caller-supplied selected calendar; basename is a label, not a path or a feed; "
    "filename and consent assertion not independently verified"
)


class SelectedCalendarFault(ValueError):
    """Bounded upload fault. The message never includes a filename or bytes."""

    def __init__(self, reason):
        if reason not in _REASONS:
            raise ValueError("unknown selected calendar reason")
        self.reason = reason
        super().__init__(reason)


@dataclass(frozen=True)
class SelectedCalendar:
    filename: str
    content: bytes
    sha256: str
    origin: str
    parsed: dict


def validate_calendar_upload(filename, chunks, human_selected):
    """Return one frozen calendar record, or raise SelectedCalendarFault."""
    if human_selected is not True:
        raise SelectedCalendarFault("consent")
    name = _filename(filename)
    content = _content(chunks)
    parsed = _parsed(content)
    return SelectedCalendar(
        filename=name,
        content=content,
        sha256=hashlib.sha256(content).hexdigest(),
        origin=_ORIGIN,
        parsed=parsed,
    )


def _filename(filename):
    if type(filename) is not str or _forbidden_name(filename):
        raise SelectedCalendarFault("filename")
    raw = _utf8(filename)
    if not raw:
        raise SelectedCalendarFault("filename")
    if len(raw) > _NAME_CAP:
        raise SelectedCalendarFault("filename-bound")
    if not filename.lower().endswith(".ics"):
        raise SelectedCalendarFault("filename")
    if not filename[:-4].strip():
        raise SelectedCalendarFault("filename")
    return filename


def _forbidden_name(filename):
    if "/" in filename or "\\" in filename:
        return True
    return any(unicodedata.category(char) == "Cc" for char in filename)


def _content(chunks):
    if type(chunks) is not list or not 1 <= len(chunks) <= _CHUNK_COUNT:
        raise SelectedCalendarFault("chunks")
    parts = []
    for chunk in chunks:
        if type(chunk) is not str or not chunk or "\x00" in chunk:
            raise SelectedCalendarFault("chunks")
        raw = _utf8(chunk)
        if len(raw) > _CHUNK_CAP:
            raise SelectedCalendarFault("chunks-bound")
        parts.append(raw)
    content = b"".join(parts)
    if len(content) > _TOTAL_CAP:
        raise SelectedCalendarFault("chunks-bound")
    try:
        content.decode("utf-8")
    except UnicodeDecodeError:
        raise SelectedCalendarFault("encoding") from None
    return content


def _parsed(content):
    try:
        result = ics_candidates(content)
    except Exception:
        raise SelectedCalendarFault("calendar-calendar") from None
    if type(result) is not dict:
        raise SelectedCalendarFault("calendar-calendar")
    if result.get("status") == "calendar-refused":
        reason = result.get("reason")
        if reason not in _PARSER:
            raise SelectedCalendarFault("calendar-calendar")
        raise SelectedCalendarFault("calendar-" + reason)
    candidates = result.get("candidates")
    unparsed = result.get("unparsed")
    coverage = result.get("coverage")
    if (result.get("status") != "calendar-candidates" or type(candidates) is not list
            or type(unparsed) is not list or coverage not in ("complete", "partial")):
        raise SelectedCalendarFault("calendar-calendar")
    if (coverage == "complete") != (unparsed == []):
        raise SelectedCalendarFault("calendar-calendar")
    return copy.deepcopy(result)


def _utf8(text):
    try:
        return text.encode("utf-8")
    except UnicodeEncodeError:
        raise SelectedCalendarFault("encoding") from None
