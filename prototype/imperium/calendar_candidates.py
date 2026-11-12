"""Pure selected-calendar reader. Bytes in, candidate records out.

This is a bounded RFC 5545 subset, not a calendar sync and not proof that
every iCalendar document was understood. Numeric UTC offsets are refused.
Quotes are original slices. Unfolded values stay in a separate record.
"""

from __future__ import annotations

from datetime import date


_FILE_CAP = 16384
_COMPONENT_CAP = 100
_QUOTE_CAP = 768
_UID_CAP = 256
_TEXT_CAP = 256
_FILE_REASONS = frozenset({"encoding", "bounds", "framing", "nesting", "calendar"})
_ROW_REASONS = frozenset({
    "utc-offset", "floating", "tzid", "recurrence", "nested-component",
    "other-component", "cancelled-in-source", "duplicate-uid", "uid-bound",
    "uid-missing", "value-type", "range", "quote-bound", "duplicate-property",
    "missing-property", "duration",
})
_RECURRENCE = frozenset({"rrule", "rdate", "exdate", "exrule", "recurrence-id"})
_ONCE = frozenset({"uid", "dtstart", "dtend", "summary", "sequence", "status"})


class _Stop(Exception):
    def __init__(self, reason):
        self.reason = reason


def ics_candidates(content):
    """Read one synthetic calendar. Refusal returns no component prefix."""
    try:
        root = _document(content)
    except _Stop as stopped:
        return _refused(stopped.reason)
    rows = [_direct(child) for child in root["children"]]
    _mark_duplicates(rows)
    candidates = [row["public"] for row in rows if row["kind"] == "candidate"]
    unparsed = [row["public"] for row in rows if row["kind"] == "unparsed"]
    coverage = "complete" if not unparsed else "partial"
    return {"status": "calendar-candidates", "coverage": coverage,
            "candidates": candidates, "unparsed": unparsed}


def _refused(reason):
    if reason not in _FILE_REASONS:
        raise _Stop("calendar")
    return {"status": "calendar-refused", "coverage": "refused", "reason": reason,
            "candidates": [], "unparsed": []}


def _logical_lines(content):
    if not content.endswith(b"\r\n"):
        raise _Stop("framing")
    physical = []
    cursor = 0
    while cursor < len(content):
        if content[cursor:cursor + 1] == b"\n":
            raise _Stop("framing")
        mark = content.find(b"\r\n", cursor)
        if mark < 0:
            raise _Stop("framing")
        chunk = content[cursor:mark]
        if b"\r" in chunk or b"\n" in chunk:
            raise _Stop("framing")
        physical.append((cursor, mark + 2, chunk.decode("utf-8")))
        cursor = mark + 2
    grouped = []
    index = 0
    while index < len(physical):
        start, end, text = physical[index]
        if text[:1] in (" ", "\t"):
            raise _Stop("framing")
        parts = [text]
        index += 1
        while index < len(physical) and physical[index][2][:1] in (" ", "\t"):
            continued = physical[index][2]
            if continued == "":
                raise _Stop("framing")
            parts.append(continued[1:])
            end = physical[index][1]
            index += 1
        if not parts[0] and len(parts) == 1:
            raise _Stop("framing")
        grouped.append({"start": start, "end": end, "text": "".join(parts)})
    return grouped


def _component(lines, index, state):
    state["count"] += 1
    opened = _boundary(lines[index])
    if opened is None or opened[0] != "begin":
        raise _Stop("nesting")
    name = opened[1]
    start = lines[index]["start"]
    index += 1
    props = []
    children = []
    while index < len(lines):
        boundary = _boundary(lines[index])
        if boundary is not None and boundary[0] == "end":
            if boundary[1] != name:
                raise _Stop("nesting")
            return index + 1, {"name": name, "start": start, "end": lines[index]["end"],
                               "props": props, "children": children}
        if boundary is not None:
            # Stop before descending. A 16KiB file can nest past the
            # recursion limit, and the cap has to refuse that with no prefix.
            if state["depth"] + 1 > _COMPONENT_CAP or state["count"] > _COMPONENT_CAP:
                raise _Stop("bounds")
            state["depth"] += 1
            index, child = _component(lines, index, state)
            state["depth"] -= 1
            children.append(child)
            continue
        props.append(_property(lines[index]))
        index += 1
    raise _Stop("nesting")


def _boundary(line):
    prop = _property(line, strict=False)
    if prop is None or prop["name"] not in ("begin", "end"):
        return None
    if prop["params"] or not _token(prop["value"]) or prop["value"] != prop["value"].strip():
        raise _Stop("nesting")
    return prop["name"], prop["value"].casefold()


def _property(line, strict=True):
    text = line["text"]
    colon = text.find(":")
    if colon <= 0 or '"' in text[:colon]:
        if strict:
            raise _Stop("framing")
        return None
    left, value = text[:colon], text[colon + 1:]
    pieces = left.split(";")
    if not _token(pieces[0]):
        if strict:
            raise _Stop("framing")
        return None
    params = []
    for piece in pieces[1:]:
        if "=" not in piece or piece.startswith("="):
            if strict:
                raise _Stop("framing")
            return None
        param_name, param_value = piece.split("=", 1)
        if not _token(param_name):
            if strict:
                raise _Stop("framing")
            return None
        params.append((param_name.casefold(), param_value))
    return {"name": pieces[0].casefold(), "params": tuple(params), "value": value,
            "start": line["start"], "end": line["end"]}


def _token(value):
    return type(value) is str and bool(value) and all(
        char.isascii() and (char.isalnum() or char == "-") for char in value)


def _calendar_properties(props):
    found = {}
    for prop in props:
        if len(prop["value"].encode("utf-8")) > _TEXT_CAP:
            raise _Stop("calendar")
        if prop["name"] in ("version", "prodid", "calscale", "method"):
            found.setdefault(prop["name"], []).append(prop)
    version = found.get("version", [])
    prodid = found.get("prodid", [])
    if (len(version) != 1 or version[0]["params"] or version[0]["value"] != "2.0"
            or len(prodid) != 1 or not prodid[0]["value"]
            or len(prodid[0]["value"].encode("utf-8")) > _TEXT_CAP):
        raise _Stop("calendar")
    scales = found.get("calscale", [])
    if len(scales) > 1 or (scales and (scales[0]["params"] or scales[0]["value"].casefold() != "gregorian")):
        raise _Stop("calendar")
    methods = found.get("method", [])
    if len(methods) > 1:
        raise _Stop("calendar")


def _direct(child):
    span = {"start": child["start"], "end": child["end"]}
    if child["name"] != "vevent":
        return _unparsed(span, "other-component", _short_uid(child))
    if child["children"]:
        return _unparsed(span, "nested-component", _short_uid(child))
    grouped = {}
    for prop in child["props"]:
        grouped.setdefault(prop["name"], []).append(prop)
    if any(name in grouped for name in _RECURRENCE) or any(
            param == "range" for prop in child["props"] for param, _value in prop["params"]):
        return _unparsed(span, "recurrence", _short_uid(child))
    if any(len(grouped[name]) > 1 for name in _ONCE if name in grouped):
        return _unparsed(span, "duplicate-property", _short_uid(child))
    uid_prop = grouped.get("uid", [])
    if not uid_prop:
        return _unparsed(span, "uid-missing", None)
    uid = uid_prop[0]["value"]
    if uid == "":
        return _unparsed(span, "uid-missing", None)
    if len(uid.encode("utf-8")) > _UID_CAP:
        return _unparsed(span, "uid-bound", None)
    status = grouped.get("status", [])
    if status and status[0]["value"].casefold() == "cancelled":
        return _unparsed(span, "cancelled-in-source", uid)
    if "duration" in grouped:
        return _unparsed(span, "duration", uid)
    start = _when(grouped.get("dtstart", []))
    if start[0] == "missing":
        return _unparsed(span, "missing-property", uid)
    if start[0] != "ok":
        return _unparsed(span, start[0], uid)
    end = _when(grouped.get("dtend", []))
    if end[0] not in ("ok", "missing"):
        return _unparsed(span, end[0], uid)
    if end[0] == "ok" and end[1] != start[1]:
        return _unparsed(span, "value-type", uid)
    if end[0] == "ok" and end[2] <= start[2]:
        return _unparsed(span, "range", uid)
    summary = _plain(grouped.get("summary", []))
    sequence = _sequence(grouped.get("sequence", []))
    if summary is _Bad or sequence is _Bad:
        return _unparsed(span, "value-type", uid)
    if child["end"] - child["start"] > _QUOTE_CAP:
        return _unparsed(span, "quote-bound", uid)
    return {"kind": "candidate", "uid": uid, "public": {
        "start": child["start"], "end": child["end"],
        "quote": _quote(child),
        "semantic": {"uid": uid, "summary": summary, "dtstart": start[2],
                     "dtend": None if end[0] == "missing" else end[2],
                     "value_type": start[1], "sequence": sequence},
        "schedule_eligible": False}}


class _Bad:
    pass


def _short_uid(child):
    found = [prop["value"] for prop in child["props"] if prop["name"] == "uid"]
    if len(found) != 1 or found[0] == "" or len(found[0].encode("utf-8")) > _UID_CAP:
        return None
    return found[0]


def _unparsed(span, reason, uid):
    if reason not in _ROW_REASONS:
        raise _Stop("calendar")
    row = {"start": span["start"], "end": span["end"], "reason": reason}
    if uid is not None and reason not in ("uid-missing", "uid-bound"):
        row["uid"] = uid
    return {"kind": "unparsed", "uid": uid, "public": row}


def _mark_duplicates(rows):
    groups = {}
    for index, row in enumerate(rows):
        if row["uid"] is not None:
            groups.setdefault(row["uid"], []).append(index)
    for uid, indexes in groups.items():
        if len(indexes) < 2:
            continue
        for index in indexes:
            span = rows[index]["public"]
            rows[index] = _unparsed(
                {"start": span["start"], "end": span["end"]}, "duplicate-uid", uid)


def _when(props):
    if not props:
        return ("missing",)
    if len(props) != 1:
        return ("duplicate-property",)
    prop = props[0]
    names = [name for name, _value in prop["params"]]
    if names.count("value") > 1:
        return ("value-type",)
    if "tzid" in names:
        return ("tzid",)
    if set(names) - {"value"}:
        return ("value-type",)
    declared = None
    for name, raw in prop["params"]:
        if name == "value":
            declared = raw.casefold()
    value = prop["value"]
    if _offset(value):
        return ("utc-offset",)
    if declared == "date":
        if _date(value):
            return ("ok", "date", value)
        return ("value-type",)
    if declared not in (None, "date-time"):
        return ("value-type",)
    if _utc(value):
        return ("ok", "date-time", value)
    if _floating(value):
        return ("floating",)
    return ("value-type",)


def _offset(value):
    """RFC 5545 numeric offsets, including the forbidden 19980119T230000-0800 form."""
    if len(value) < 16 or value[8:9] != "T" or value[15:16] not in "+-":
        return False
    rest = value[16:]
    if len(rest) == 4 and _ascii_digits(rest):
        return True
    return (len(rest) == 5 and rest[2:3] == ":" and _ascii_digits(rest[:2])
            and _ascii_digits(rest[3:]))


def _ascii_digits(value):
    return bool(value) and all("0" <= char <= "9" for char in value)


def _date(value):
    if len(value) != 8 or not _ascii_digits(value):
        return False
    year, month, day = int(value[:4]), int(value[4:6]), int(value[6:])
    try:
        date(year, month, day)
    except ValueError:
        return False
    return True


def _utc(value):
    if (len(value) != 16 or value[8:9] != "T" or value[15:] != "Z"
            or not _ascii_digits(value[:8]) or not _ascii_digits(value[9:15])):
        return False
    if not _date(value[:8]):
        return False
    hour, minute, second = int(value[9:11]), int(value[11:13]), int(value[13:15])
    return hour <= 23 and minute <= 59 and second <= 59


def _floating(value):
    return (len(value) == 15 and value[8:9] == "T" and _ascii_digits(value[:8])
            and _ascii_digits(value[9:]))


def _plain(props):
    if not props:
        return None
    if len(props) != 1 or len(props[0]["value"].encode("utf-8")) > _QUOTE_CAP:
        return _Bad
    return props[0]["value"]


def _sequence(props):
    if not props:
        return None
    if len(props) != 1:
        return _Bad
    value = props[0]["value"]
    if (not _ascii_digits(value) or len(value) > 10
            or (len(value) > 1 and value[0] == "0")):
        return _Bad
    if int(value) <= 2147483647:
        return value
    return _Bad


def _quote(child):
    # The caller validates the surrounding bytes. The slice is original.
    return child["quote"]


def _document(content):
    if type(content) is not bytes or b"\x00" in content:
        raise _Stop("encoding")
    if not content or len(content) > _FILE_CAP:
        raise _Stop("bounds")
    try:
        content.decode("utf-8")
    except UnicodeDecodeError:
        raise _Stop("encoding") from None
    logical = _logical_lines(content)
    if not logical or not _is_boundary(logical[0], "begin", "vcalendar"):
        raise _Stop("calendar")
    index, root = _component(logical, 0, {"count": 0, "depth": 0})
    if index != len(logical) or root["name"] != "vcalendar":
        raise _Stop("calendar")
    _calendar_properties(root["props"])
    _attach_quotes(root, content)
    return root


def _is_boundary(line, kind, name):
    found = _boundary(line)
    return found == (kind, name)


def _attach_quotes(component, content):
    component["quote"] = content[component["start"]:component["end"]].decode("utf-8")
    for child in component["children"]:
        _attach_quotes(child, content)
