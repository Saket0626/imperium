"""Pure bounded metadata decoder for one supplied Canvas Assignment JSON.

No account, filesystem, network, model, HTML rendering or planning authority.
Requester-relative fields in a supplied file are claims, not authenticated
student-effective deadlines. Field citations/admission are separate adapters.
"""
import datetime
import hashlib
from html.parser import HTMLParser
import json
import math
import re

from .planning_time import TimeFault, parse_date, parse_instant, resolve_local


PROFILE = "canvas-assignment-metadata-v1"
INPUT_CAP = 65536
INT_MIN, INT_MAX = -(2 ** 63), 2 ** 63 - 1
_DATES = ("due_at", "unlock_at", "lock_at", "updated_at")
_FLAGS = ("has_overrides", "published", "only_visible_to_overrides", "locked_for_user")
_FIELDS = ("id", "course_id", "name") + _DATES + _FLAGS
_OMITTED = {
    "description": "html-unread", "all_dates": "date-variants-unresolved",
    "overrides": "override-targets-unresolved", "submission": "submission-unread",
    "has_submitted_submissions": "not-current-student-submission-proof",
    "assignment_visibility": "student-identities-unread",
    "html_url": "url-unread", "submissions_download_url": "url-unread",
    "external_tool_tag_attributes": "external-tool-unread",
    "rubric": "grading-unread", "rubric_settings": "grading-unread",
    "integration_data": "integration-unread",
}
_TIMESTAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T(?:[01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9]"
    r"(?:\.[0-9]{1,6})?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])\Z")
_ID = re.compile(r"[1-9][0-9]{0,18}\Z")


class _Invalid(Exception):
    pass


def _pairs(pairs):
    if len(pairs) > 128:
        raise _Invalid("structure-bounds")
    result = {}
    for key, value in pairs:
        if key in result:
            raise _Invalid("duplicate-key")
        result[key] = value
    return result


def _integer(text):
    if len(text) > 20:
        raise _Invalid("integer-bounds")
    value = int(text)
    if not INT_MIN <= value <= INT_MAX:
        raise _Invalid("integer-bounds")
    return value


def _float(text):
    if len(text) > 64:
        raise _Invalid("number-bounds")
    value = float(text)
    if not math.isfinite(value):
        raise _Invalid("nonfinite")
    return value


def _constant(_text):
    raise _Invalid("nonfinite")


def _preflight(text):
    # Bound nesting BEFORE json.loads, including ignored private/HTML fields.
    depth = 0
    quoted = escaped = False
    for char in text:
        if quoted:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                quoted = False
        elif char == '"':
            quoted = True
        elif char in "[{":
            depth += 1
            if depth > 16:
                raise _Invalid("structure-bounds")
        elif char in "]}":
            depth -= 1
            if depth < 0:
                raise _Invalid("json")
    if depth or quoted:
        raise _Invalid("json")


def _bounded_values(value):
    pending = [value]
    count = 0
    while pending:
        item = pending.pop()
        count += 1
        if count > 4096:
            raise _Invalid("structure-bounds")
        if type(item) is dict:
            for key, child in item.items():
                _string(key, 128)
                pending.append(child)
        elif type(item) is list:
            if len(item) > 256:
                raise _Invalid("structure-bounds")
            pending.extend(item)
        elif type(item) is str:
            _string(item, 32768, allow_empty=True)


def _string(value, cap, allow_empty=False):
    if type(value) is not str or "\x00" in value or (not allow_empty and not value.strip()):
        raise _Invalid("string")
    try:
        if len(value.encode("utf-8")) > cap:
            raise _Invalid("string-bounds")
    except UnicodeEncodeError:
        raise _Invalid("encoding") from None
    return value


def _identity(value):
    if type(value) is int and 1 <= value <= INT_MAX:
        return str(value), "integer"
    if type(value) is str and _ID.fullmatch(value) and int(value) <= INT_MAX:
        return value, "string"
    raise _Invalid("identity")


def _field(resource, name):
    if name not in resource:
        return {"state": "missing"}
    value = resource[name]
    if value is None:
        if name in ("id", "course_id", "name"):
            raise _Invalid("required-field")
        return {"state": "null", "kind": "null", "value": None}
    if name in ("id", "course_id"):
        value, kind = _identity(value)
    elif name == "name":
        value, kind = _string(value, 256), "string"
    elif name in _FLAGS:
        if type(value) is not bool:
            raise _Invalid("boolean")
        kind = "boolean"
    else:
        if type(value) is not str or not _TIMESTAMP.fullmatch(value):
            raise _Invalid("timestamp-profile")
        try:
            datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            raise _Invalid("timestamp-profile") from None
        kind = "timestamp-claim"
    result = {"state": "value", "kind": kind, "value": value}
    if kind == "timestamp-claim":
        result["offset_semantics"] = ("unknown-local-offset" if value.endswith("-00:00")
                                      else "explicit-offset-claim")
    return result


def _assignment_resource(content):
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        raise _Invalid("encoding") from None
    _preflight(text)
    try:
        value = json.loads(text, object_pairs_hook=_pairs, parse_int=_integer,
                           parse_float=_float, parse_constant=_constant)
    except (ValueError, RecursionError):
        raise _Invalid("json") from None
    if type(value) is not dict:
        raise _Invalid("resource-shape")
    _bounded_values(value)
    if any(name not in value for name in ("id", "course_id", "name")):
        raise _Invalid("required-field")
    fields = {"/" + name: _field(value, name) for name in _FIELDS}
    return value, fields


def decode_canvas_assignment(content):
    """Closed refusal has no assignment data; accepted output is metadata only.

    IDs are exact positive signed64 integers/decimal strings, returned as strings
    for JSON consumers. Timestamp strings remain unnormalized/unresolved claims.
    Unsupported ID/date encodings refuse this profile, not all possible Canvas.
    """
    digest = None
    size = len(content) if type(content) is bytes else None
    try:
        if type(content) is not bytes:
            raise _Invalid("input")
        if not 1 <= size <= INPUT_CAP:
            raise _Invalid("input-bounds")
        digest = hashlib.sha256(content).hexdigest()
        value, fields = _assignment_resource(content)
        omitted = []
        for name, reason in _OMITTED.items():
            if name in value:
                omitted.append({"field": name, "reason": reason,
                                "state": "null" if value[name] is None else "present-unread"})
        return {
            "status": "canvas-assignment-snapshot", "profile": PROFILE,
            "coverage": "metadata-only; supplied single resource; not course or account coverage",
            "resource_sha256": digest, "resource_bytes": size,
            "assignment": {name: fields["/" + name]["value"] for name in ("id", "course_id", "name")},
            "fields": fields, "omitted": omitted,
            "unknown_field_count": len(set(value) - set(_FIELDS) - set(_OMITTED)),
            "unresolved": ["requester-identity", "enrollment", "date-applicability",
                           "authenticity", "freshness", "submission", "signup"],
            "authority": "supplied-resource-claims-only", "schedule_eligible": False,
        }
    except _Invalid as error:
        return {"status": "refused", "reason": str(error),
                "resource_sha256": digest, "resource_bytes": size}


_INSTRUCTION_PROFILE = "canvas-assignment-inert-instructions-v1"
_INSTRUCTION_LIMIT = 8192


class _InstructionFragment(HTMLParser):
    """Deliberately narrow fragment grammar; never render or resolve links."""

    _BLOCKS = frozenset(("p", "div", "blockquote", "ul", "ol", "li",
                         "h1", "h2", "h3", "h4", "h5", "h6"))
    _INLINE = frozenset(("b", "strong", "i", "em", "span", "u", "s", "a",
                         "code", "sub", "sup"))

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.parts = []
        self.nodes = 0
        self.omitted_links = 0

    def _node(self):
        self.nodes += 1
        if self.nodes > 1024:
            raise _Invalid("instruction-structure-bounds")

    def handle_starttag(self, tag, attrs):
        self._node()
        if tag not in self._BLOCKS | self._INLINE | {"br"}:
            raise _Invalid("instruction-unsupported-markup")
        names = [name for name, _ in attrs]
        if attrs and (tag != "a" or names != ["href"]):
            raise _Invalid("instruction-unsupported-attributes")
        if tag == "a" and attrs:
            self.omitted_links += 1
        if tag in self._BLOCKS or tag == "br":
            self.parts.append("\n")
        if tag != "br":
            if len(self.stack) >= 24:
                raise _Invalid("instruction-structure-bounds")
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        if tag != "br":
            raise _Invalid("instruction-unsupported-markup")
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        self._node()
        if not self.stack or self.stack.pop() != tag:
            raise _Invalid("instruction-unbalanced-markup")
        if tag in self._BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data):
        self._node()
        if any((ord(char) < 32 and char not in "\t\r\n") or ord(char) == 127 for char in data):
            raise _Invalid("instruction-control-character")
        # Collapse source formatting whitespace without splitting inline words.
        self.parts.append(re.sub(r"\s+", " ", data))

    def handle_comment(self, data):
        raise _Invalid("instruction-unsupported-markup")

    def handle_decl(self, decl):
        raise _Invalid("instruction-unsupported-markup")

    def unknown_decl(self, data):
        raise _Invalid("instruction-unsupported-markup")

    def handle_pi(self, data):
        raise _Invalid("instruction-unsupported-markup")

    def instruction_text(self, *, limit=_INSTRUCTION_LIMIT):
        if self.rawdata:
            raise _Invalid("instruction-incomplete-markup")
        self.close()
        if self.stack:
            raise _Invalid("instruction-unbalanced-markup")
        lines = (re.sub(r" +", " ", line).strip() for line in "".join(self.parts).split("\n"))
        result = "\n".join(line for line in lines if line)
        if len(result.encode("utf-8")) > limit:
            raise _Invalid("instruction-text-bounds")
        return result


def extract_canvas_assignment_instructions(content, *, include_planning_claims=False):
    """Extract bounded inert text with provenance, without granting any use.

    This profile accepts a small HTML subset and omits link destinations.
    Unsupported, ambiguous, or over-limit descriptions produce no partial text.
    The caller still needs authenticated source binding and an admitted use.
    """
    digest = None
    try:
        if type(content) is not bytes or not 1 <= len(content) <= INPUT_CAP:
            raise _Invalid("instruction-input-bounds")
        digest = hashlib.sha256(content).hexdigest()
        resource, fields = _assignment_resource(content)
        description = resource.get("description")
        if type(description) is not str or not description.strip():
            raise _Invalid("instruction-description-unavailable")
        fragment = _InstructionFragment()
        fragment.feed(description)
        text = fragment.instruction_text()
        if not text:
            raise _Invalid("instruction-description-unavailable")
        result = {
            "status": "extracted", "profile": _INSTRUCTION_PROFILE,
            "resource_sha256": digest, "locator": "/description",
            "assignment_id": fields["/id"]["value"], "course_id": fields["/course_id"]["value"],
            "text": text, "omitted_link_destinations": fragment.omitted_links,
            "coverage": "inert text subset; formatting, link destinations and external content not verified",
            "authority": "source content only; no permission, action or completion evidence",
        }
        if include_planning_claims:
            due = fields["/due_at"]
            result["planning_claims"] = {"title": fields["/name"]["value"],
                                         "due_state": due["state"], "due_at": due.get("value")}
        return result
    except _Invalid as error:
        return {"status": "refused", "profile": _INSTRUCTION_PROFILE,
                "resource_sha256": digest, "reason": str(error)}


def _agenda_due(row):
    if 'due_at' not in row:
        return 'missing', None, None
    reported = row['due_at']
    if reported is None:
        return 'null', None, None
    if type(reported) is not str or not _TIMESTAMP.fullmatch(reported):
        return 'invalid', None, None
    # The planner accepts exact seconds. Compare provider fractional seconds
    # here without rounding the source claim or changing the approved window.
    fraction = re.search(r'\.([0-9]{1,6})(?=Z|[+-])', reported)
    instant_wire = reported[:fraction.start()] + reported[fraction.end():] if fraction else reported
    try:
        parse_date(instant_wire[:10])
        instant = parse_instant(instant_wire, None)
    except TimeFault as error:
        if str(error) == 'unknown-offset':
            return 'unknown-offset', reported, None
        return 'invalid', None, None
    if fraction:
        instant += datetime.timedelta(microseconds=int(fraction[1].ljust(6, '0')))
    return 'value', reported, instant


def canvas_deadline_window(start_day, end_day, zone):
    """Interpret the exact approved civil days in the approved named zone."""
    days = (parse_date(end_day) - parse_date(start_day)).days
    if not 1 <= days <= 7:
        raise TimeFault('deadline-window')
    return (resolve_local(start_day, '00:00:00', zone),
            resolve_local(end_day, '00:00:00', zone))


def project_canvas_deadline_page(content, course_id, start_day, end_day, zone):
    """Keep titles and reported deadline evidence for one admitted Canvas page."""
    from .canvas_instructors import _load

    start, end = canvas_deadline_window(start_day, end_day, zone)
    course = _identity(course_id)[0]
    rows = _load(content, list)
    if len(rows) > 10:
        raise _Invalid('deadline-page-bound')
    seen = set()
    in_window, unresolved = [], []
    outside = 0
    for row in rows:
        if type(row) is not dict:
            raise _Invalid('deadline-item')
        assignment = _field(row, 'id').get('value')
        row_course = _field(row, 'course_id').get('value')
        title = _field(row, 'name').get('value')
        if not assignment or not title or row_course != course or assignment in seen:
            raise _Invalid('deadline-item')
        seen.add(assignment)
        if any(ord(char) < 32 or 127 <= ord(char) < 160 for char in title):
            raise _Invalid('deadline-title')
        item = dict(assignment_id=assignment, title=title)
        state, reported, due = _agenda_due(row)
        if state != 'value':
            evidence = dict(item, due_state=state)
            if state == 'unknown-offset':
                evidence['due_at'] = reported
            unresolved.append(evidence)
            continue
        if start <= due < end:
            in_window.append((due, dict(item, due_state='value', due_at=reported)))
        else:
            outside += 1
    in_window.sort(key=lambda item: (item[0], int(item[1]['assignment_id'])))
    return dict(in_window=[item for _, item in in_window], unresolved=unresolved,
                outside_window_count=outside, coverage_complete=False)


def validate_deadline_reply(view, origin):
    """Validate the closed agenda profile before sharing it with the native owner."""
    fields = {'profile','origin','course_id','deadline_window','in_window','unresolved',
              'outside_window_count','coverage_complete'}
    if 'assignment_continuation' in view:
        fields.add('assignment_continuation')
        token = view['assignment_continuation']
        if type(token) is not str or not re.fullmatch('[a-f0-9]{32}',token):
            raise ValueError('deadline-continuation')
    if (set(view) != fields or view['profile'] != 'canvas-discover-assignment-deadlines-v1'
            or view['origin'] != origin or _identity(view['course_id'])[0] != view['course_id']
            or view['coverage_complete'] is not False):
        raise ValueError('deadline-profile')
    window = view['deadline_window']
    if type(window) is not dict or set(window) != {'start_day','end_day','zone'}:
        raise ValueError('deadline-window')
    start, end = canvas_deadline_window(**window)
    selected, unresolved = view['in_window'], view['unresolved']
    outside = view['outside_window_count']
    if (type(selected) is not list or type(unresolved) is not list or type(outside) is not int
            or outside < 0 or len(selected)+len(unresolved)+outside > 10):
        raise ValueError('deadline-count')
    seen = set()
    previous = None
    for entry, known in [(entry, True) for entry in selected] + [(entry, False) for entry in unresolved]:
        if type(entry) is not dict:
            raise ValueError('deadline-entry')
        due_state = entry.get('due_state')
        expected = {'assignment_id','title','due_state'}
        if known or due_state == 'unknown-offset':
            expected.add('due_at')
        if set(entry) != expected:
            raise ValueError('deadline-entry')
        identifier = entry['assignment_id']
        if _identity(identifier)[0] != identifier or identifier in seen:
            raise ValueError('deadline-identity')
        title = _string(entry['title'], 256)
        if any(ord(c)<32 or 127<=ord(c)<160 for c in title):
            raise ValueError('deadline-title')
        seen.add(identifier)
        if known:
            if due_state != 'value':
                raise ValueError('deadline-state')
            state, _, instant = _agenda_due(entry)
            if state != 'value':
                raise ValueError('deadline-instant')
            key = (instant, int(identifier))
            if not start <= instant < end or (previous is not None and key < previous):
                raise ValueError('deadline-range')
            previous = key
        elif due_state == 'unknown-offset':
            state, _, _ = _agenda_due(entry)
            if state != 'unknown-offset':
                raise ValueError('deadline-state')
        elif due_state not in ('missing','null','invalid'):
            raise ValueError('deadline-state')
    return view
