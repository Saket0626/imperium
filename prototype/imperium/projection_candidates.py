"""Separate projection candidate batch. Not an admission and not a calendar-v1 index.

A named-zone RECURRENCE-ID is not associated here. This adapter does not read
timezone files and does not infer an override from a unique component, a moved
DTSTART, or a summary. Exact UTC recurrence identity is the only override match.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import re
import unicodedata

from .broker import SourceSnapshot
from .reviewed_obligations import validate_citation
from .calendar_candidates import _document, _Stop as CalendarParseError

_PREVIEW = frozenset({"status", "occurrences", "omitted", "input_hash", "evidence",
                      "window_start", "window_end", "schedule_eligible"})
_ROW = frozenset({"uid", "original_start", "start", "end", "summary", "status",
                  "nominal_seconds", "elapsed_seconds", "temporal_review"})
_EVIDENCE = frozenset({"uid", "start", "end", "quote", "tzids"})
_STATUSES = frozenset({"", "TENTATIVE", "CONFIRMED", "CANCELLED"})
_REASONS = frozenset({"profile", "hash", "span", "identity", "bound", "non-utc-rid"})
_INSTANT = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
_UTC_VALUE = re.compile(r"[0-9]{8}T[0-9]{6}Z")
_LINE = re.compile(r"^(?P<name>[A-Za-z0-9-]+)(?P<params>(?:;[A-Za-z0-9-]+=[^:;]*)*):(?P<value>.*)$")


class ProjectionCandidateError(ValueError):
    def __init__(self, reason):
        if reason not in _REASONS:
            raise ValueError("unknown projection candidate reason")
        self.reason = reason
        super().__init__(reason)


def projection_candidates(preview, content, snapshot):
    """Build confirmable rows from one successful preview. Raises instead of returning a prefix."""
    if type(content) is not bytes or not 1 <= len(content) <= 16384 or type(snapshot) is not SourceSnapshot:
        raise ProjectionCandidateError("profile")
    if content != snapshot.content or type(snapshot.sha256) is not str:
        raise ProjectionCandidateError("hash")
    digest = hashlib.sha256(content).hexdigest()
    if digest != snapshot.sha256 or type(snapshot.generation) is not int:
        raise ProjectionCandidateError("hash" if digest != snapshot.sha256 else "profile")
    if (type(snapshot.source_id) is not str or not 1 <= len(snapshot.source_id) <= 120
            or type(snapshot.revision) is not str or not 1 <= len(snapshot.revision) <= 64
            or snapshot.revision != "selected-calendar-v1" or snapshot.generation < 1
            or re.fullmatch(r"calendar:[A-Za-z0-9-]{1,64}",snapshot.source_id) is None
            or snapshot.grant_id != "calendar-upload:"+snapshot.source_id.split(":",1)[1]):
        raise ProjectionCandidateError("profile")
    start, end = _window(preview, digest)
    occurrences, omitted = _split(preview, (start, end))
    components = _components(preview["evidence"], content, snapshot)
    if any(item["non_utc_rid"] for item in components):
        raise ProjectionCandidateError("non-utc-rid")
    grouped = _group(components)
    candidates, withheld, seen = [], [], set()
    for row, is_omitted in [(item, False) for item in occurrences] + [(item, True) for item in omitted]:
        key = (row["uid"], row["original_start"])
        group = grouped.get(row["uid"])
        if key in seen or group is None or row["original_start"] in group["exdates"]:
            raise ProjectionCandidateError("identity")
        seen.add(key)
        matches = [item for item in group["overrides"] if item["rid"] == row["original_start"]]
        if len(matches) != (1 if matches else 0):
            raise ProjectionCandidateError("identity")
        chosen = matches[0] if matches else group["master"]
        if matches:
            if chosen["utc_start"] != row["start"] or chosen["utc_end"] != row["end"]:
                raise ProjectionCandidateError("identity")
        elif row["start"] != row["original_start"]:
            raise ProjectionCandidateError("identity")
        expected_status=chosen["source_status"] or ""
        if row["status"] != expected_status:
            raise ProjectionCandidateError("identity")
        # Do not resolve an explicit cancellation conflict into planning authority.
        if not is_omitted and group["master"]["source_status"] == "CANCELLED":
            raise ProjectionCandidateError("identity")
        record = _record(row, is_omitted)
        if is_omitted:
            withheld.append(record)
            continue
        record["citation"] = dict(chosen["citation"])
        record["quote"] = chosen["quote"]
        record["evidence"] = [{"kind": "master", "citation": dict(group["master"]["citation"]),
                               "quote": group["master"]["quote"]}]
        if matches:
            record["evidence"].append({"kind": "override", "citation": dict(chosen["citation"]),
                                       "quote": chosen["quote"]})
        candidates.append(record)
    return {"status": "projection-candidates", "authority": "projection-candidate-batch",
            "admission": "unavailable", "schedule_eligible": False, "coverage": "window",
            "override_association": "utc-recurrence-id", "source_id": snapshot.source_id,
            "revision": snapshot.revision, "sha256": snapshot.sha256,
            "grant_generation": snapshot.generation, "window_start": preview["window_start"],
            "window_end": preview["window_end"], "input_hash": digest,
            "candidates": candidates, "withheld": withheld}


def _window(preview, digest):
    if type(preview) is not dict or set(preview) != _PREVIEW or preview["status"] != "projection-preview":
        raise ProjectionCandidateError("profile")
    if preview["schedule_eligible"] is not False:
        raise ProjectionCandidateError("profile")
    if preview["input_hash"] != digest:
        raise ProjectionCandidateError("hash")
    start, end = _instant(preview["window_start"]), _instant(preview["window_end"])
    if start is None or end is None or not timedelta(0) < end - start <= timedelta(days=30):
        raise ProjectionCandidateError("profile")
    return start, end


def _split(preview, window):
    occurrences, omitted = preview["occurrences"], preview["omitted"]
    if type(occurrences) is not list or type(omitted) is not list or len(occurrences) + len(omitted) > 100:
        raise ProjectionCandidateError("bound")
    return ([_timing(item, window, False) for item in occurrences],
            [_timing(item, window, True) for item in omitted])


def _timing(item, window, is_omitted):
    fields = _ROW | ({"reason"} if is_omitted else set())
    if type(item) is not dict or set(item) != fields:
        raise ProjectionCandidateError("profile")
    start, end, original = (_instant(item[key]) for key in ("start", "end", "original_start"))
    nominal, elapsed = item["nominal_seconds"], item["elapsed_seconds"]
    if (None in (start, end, original) or type(nominal) is not int or type(elapsed) is not int
            or type(item["temporal_review"]) is not bool or type(item["status"]) is not str
            or item["status"] not in _STATUSES or _text(item["uid"], 256) is None
            or _text(item["summary"], 512) is None or not 0 < nominal <= 604800
            or elapsed != int((end - start).total_seconds())
            or item["temporal_review"] is not (nominal != elapsed)):
        raise ProjectionCandidateError("profile")
    if not is_omitted and (end <= start or end <= window[0] or start >= window[1] or item["status"] == "CANCELLED"):
        raise ProjectionCandidateError("profile")
    reason = item.get("reason")
    if is_omitted and (reason not in {"cancelled", "nonpositive-interval"}
                       or (reason == "cancelled" and item["status"] != "CANCELLED")
                       or (reason == "nonpositive-interval" and (end > start or item["status"] == "CANCELLED"))):
        raise ProjectionCandidateError("profile")
    return item


def _components(evidence, content, snapshot):
    if type(evidence) is not list or not 1 <= len(evidence) <= 100:
        raise ProjectionCandidateError("bound")
    try:
        root=_document(content)
    except CalendarParseError:
        raise ProjectionCandidateError("profile") from None
    if any(child["name"]!="vevent" or child["children"] for child in root["children"]):
        raise ProjectionCandidateError("profile")
    expected={(child["start"],child["end"]) for child in root["children"]}
    found, spans = [], set()
    for item in evidence:
        if type(item) is not dict or set(item) != _EVIDENCE:
            raise ProjectionCandidateError("profile")
        start, end, quote = item["start"], item["end"], item["quote"]
        if type(start) is not int or type(end) is not int or type(quote) is not str or not 0 <= start < end <= len(content):
            raise ProjectionCandidateError("span")
        try:
            raw = quote.encode("utf-8")
        except UnicodeError:
            raise ProjectionCandidateError("span") from None
        if content[start:end] != raw or not 1 <= len(raw) <= 768 or (start, end) in spans or "\x00" in quote:
            raise ProjectionCandidateError("span")
        spans.add((start, end))
        parsed = _event(quote, item["uid"], item["tzids"])
        citation = {"source_id": snapshot.source_id, "revision": snapshot.revision, "sha256": snapshot.sha256,
                    "grant_generation": snapshot.generation, "start": start, "end": end, "offset_basis": "utf8-bytes"}
        try:
            validate_citation(snapshot, citation, quote)
        except Exception:
            raise ProjectionCandidateError("span") from None
        parsed.update(quote=quote, citation=citation)
        found.append(parsed)
    if spans != expected:raise ProjectionCandidateError("span")
    return found


def _event(quote, uid, tzids):
    if not quote.endswith("\r\n") or "\n" in quote.replace("\r\n", ""):
        raise ProjectionCandidateError("span")
    physical = quote.split("\r\n")[:-1]
    lines, index = [], 0
    while index < len(physical):
        line = physical[index]
        index += 1
        while index < len(physical) and physical[index].startswith((" ", "\t")):
            line += physical[index][1:]
            index += 1
        lines.append(line)
    if len(lines) < 2 or lines[0] != "BEGIN:VEVENT" or lines[-1] != "END:VEVENT":
        raise ProjectionCandidateError("span")
    props, found = {}, set()
    for line in lines[1:-1]:
        match = _LINE.fullmatch(line)
        if match is None:
            raise ProjectionCandidateError("span")
        name = match.group("name").upper()
        if name == "BEGIN":
            raise ProjectionCandidateError("span")
        for param in match.group("params").split(";")[1:]:
            key, _, value = param.partition("=")
            if key.upper() == "TZID":
                found.add(value)
        props.setdefault(name, []).append((match.group("params"), match.group("value")))
    if type(tzids) is not list or tzids != sorted(found):
        raise ProjectionCandidateError("span")
    rows = props.get("UID", [])
    if len(rows) != 1 or rows[0][0] or rows[0][1] != uid or _text(uid, 256) is None:
        raise ProjectionCandidateError("identity")
    rid_rows = props.get("RECURRENCE-ID", [])
    if len(rid_rows) > 1:
        raise ProjectionCandidateError("identity")
    rid, non_utc = None, False
    if rid_rows:
        params, value = rid_rows[0]
        rid = None if params else _utc_instant(value)
        non_utc = rid is None
    statuses=props.get("STATUS",[])
    if len(statuses)>1 or any(params or value.upper() not in _STATUSES-{""} for params,value in statuses):
        raise ProjectionCandidateError("profile")
    status=statuses[0][1].upper() if statuses else None
    def endpoint(name):
        rows=props.get(name,[])
        if len(rows)!=1 or rows[0][0]:return None
        return _utc_instant(rows[0][1])
    return {"uid": uid, "rid": rid, "non_utc_rid": non_utc, "exdates": _exdates(props),
            "utc_start":endpoint("DTSTART"),"utc_end":endpoint("DTEND"),"source_status":status}


def _group(components):
    grouped = {}
    for item in components:
        group = grouped.setdefault(item["uid"], {"masters": [], "overrides": [], "exdates": set()})
        if item["rid"] is None and not item["non_utc_rid"]:
            group["masters"].append(item)
        elif item["rid"] is not None:
            # Override-local recurrence exclusions need their own canonical
            # component map; never promote them to master-wide exclusions.
            if item["exdates"]:
                raise ProjectionCandidateError("profile")
            group["overrides"].append(item)
        if item["rid"] is None:
            group["exdates"].update(item["exdates"])
    for group in grouped.values():
        if len(group["masters"]) != 1:
            raise ProjectionCandidateError("identity")
        group["master"] = group["masters"][0]
        seen = set()
        for item in group["overrides"]:
            if item["rid"] in seen:
                raise ProjectionCandidateError("identity")
            seen.add(item["rid"])
    return grouped


def _exdates(props):
    found = set()
    for params, value in props.get("EXDATE", []):
        values = value.split(",")
        if params or not 1 <= len(values) <= 64:
            raise ProjectionCandidateError("profile")
        instants = [_utc_instant(item) for item in values]
        if any(item is None for item in instants):
            raise ProjectionCandidateError("profile")
        found.update(instants)
    return found


def _record(row, is_omitted):
    # Preview summaries are bounded host text, not source-bound evidence.
    # Keep the exact component quote; do not promote that label to derived data.
    record = {"instance_id": row["uid"] + "\n" + row["original_start"], "uid": row["uid"],
              "original_start": row["original_start"], "confirmable": not is_omitted,
              "derived": {"start": row["start"], "end": row["end"],
                          "status": row["status"], "nominal_seconds": row["nominal_seconds"],
                          "elapsed_seconds": row["elapsed_seconds"],
                          "temporal_review": row["temporal_review"]}}
    if is_omitted:
        record["reason"] = row["reason"]
    return record


def _instant(value):
    if type(value) is not str or _INSTANT.fullmatch(value) is None:
        return None
    try:
        parsed = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    if not 2000 <= parsed.year <= 2100:
        return None
    return parsed


def _utc_instant(value):
    if type(value) is not str or _UTC_VALUE.fullmatch(value) is None:
        return None
    try:
        parsed = datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    if not 2000 <= parsed.year <= 2100:
        return None
    return parsed.strftime("%Y-%m-%dT%H:%M:%SZ")


def _text(value, limit):
    if type(value) is not str or any(unicodedata.category(char) == "Cc" for char in value):
        return None
    try:
        size = len(value.encode("utf-8"))
    except UnicodeError:
        return None
    if size > limit:
        return None
    return value
