"""Optional local calendar projection component; not connected to chat yet.

Only caller-supplied bytes enter a fixed reviewed worker. No feed, account,
source grant, enrollment, task, or scheduled action is created. Process limits
are lifecycle controls, not an OS security sandbox or an egress measurement.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
import unicodedata
from zoneinfo import ZoneInfo

from .calendar_candidates import _document, _Stop

RUNTIME = Path(__file__).resolve().parents[1] / ".runtime-review/recurrence-pilot/venv/bin/python"
WORKER = Path(__file__).with_name("calendar_projection_worker.py")
_TZDATA = RUNTIME.parents[1] / "lib/python3.14/site-packages/tzdata"
OUTPUT_CAP = 262144
TIMEOUT = 3.0
_PROPERTIES = frozenset({"uid", "dtstart", "dtend", "summary", "status", "sequence",
    "dtstamp", "rrule", "rdate", "exdate", "recurrence-id", "description", "location",
    "created", "last-modified", "transp", "class", "url"})
_DAYS = frozenset({"MO", "TU", "WE", "TH", "FR", "SA", "SU"})
_REASONS = frozenset({"input", "window", "unsupported", "history-bound", "cancel",
    "timeout", "output", "unavailable", "projection-bound", "temporal"})


class ProjectionError(ValueError):
    def __init__(self, reason):
        if reason not in _REASONS:
            raise ValueError("unknown projection reason")
        self.reason = reason
        super().__init__(reason)


def _instant(value):
    if type(value) is not str or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value):
        raise ProjectionError("window")
    try:
        result = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        raise ProjectionError("window") from None
    if not 2000 <= result.year <= 2100:
        raise ProjectionError("window")
    return result


def _cancelled(event):
    if event is None:
        return False
    try:
        return bool(event.is_set())
    except Exception:
        raise ProjectionError("cancel") from None


def preflight(content, start, end):
    """Validate the deliberate projection profile before any library is run."""
    began, stop = _instant(start), _instant(end)
    if not timedelta(0) < stop - began <= timedelta(days=30):
        raise ProjectionError("window")
    try:
        root = _document(content)
    except (_Stop, ValueError, TypeError, UnicodeError):
        raise ProjectionError("input") from None
    for prop in root["props"]:
        if (prop["name"] not in {"version", "prodid", "calscale", "method"}
                or (prop["name"] == "method" and prop["value"].upper() != "PUBLISH")):
            raise ProjectionError("unsupported")
    evidence, masters, identities = [], {}, set()
    for child in root["children"]:
        if child["name"] != "vevent" or child["children"] or child["end"]-child["start"] > 768:
            raise ProjectionError("unsupported")
        props = {}
        for prop in child["props"]:
            name = prop["name"]
            if name not in _PROPERTIES or len(prop["value"].encode("utf-8")) > 512:
                raise ProjectionError("unsupported")
            if prop["params"] and name not in {"dtstart", "dtend", "recurrence-id", "exdate", "rdate"}:
                raise ProjectionError("unsupported")
            props.setdefault(name, []).append(prop)
            if len(props[name]) > 1 and name not in {"exdate", "rdate"}:
                raise ProjectionError("unsupported")
        if any(len(props.get(name, [])) != 1 for name in ("uid", "dtstart", "dtend")):
            raise ProjectionError("unsupported")
        uid = props["uid"][0]["value"]
        if not uid or len(uid.encode("utf-8")) > 256 or any(unicodedata.category(c) == "Cc" for c in uid):
            raise ProjectionError("unsupported")
        for name in ("uid", "summary", "status", "sequence", "rrule"):
            if any(p["params"] for p in props.get(name, [])):
                raise ProjectionError("unsupported")
        if "status" in props and props["status"][0]["value"].upper() not in {"TENTATIVE", "CONFIRMED", "CANCELLED"}:
            raise ProjectionError("unsupported")
        if "sequence" in props and not re.fullmatch(r"[0-9]{1,9}", props["sequence"][0]["value"]):
            raise ProjectionError("unsupported")
        for name in ("dtstart", "dtend", "recurrence-id", "exdate", "rdate"):
            for prop in props.get(name, []):
                _date_property(prop, multiple=name in {"exdate", "rdate"})
        a, z = props["dtstart"][0], props["dtend"][0]
        nominal = (datetime.strptime(z["value"].rstrip("Z"), "%Y%m%dT%H%M%S")
                   - datetime.strptime(a["value"].rstrip("Z"), "%Y%m%dT%H%M%S"))
        if a["params"] != z["params"] or not timedelta(0) < nominal <= timedelta(days=7):
            raise ProjectionError("temporal")
        stamp = props["dtstart"][0]["value"]
        if int(stamp[:4]) < began.year - 10:
            raise ProjectionError("history-bound")
        rid = props.get("recurrence-id", [])
        if rid:
            _identity_year(rid[0])
        identity = (uid, None if not rid else (rid[0]["params"], rid[0]["value"]))
        if identity in identities:
            raise ProjectionError("unsupported")
        identities.add(identity)
        if not rid:
            masters[uid] = props["dtstart"][0]
        if "rrule" in props:
            if rid:
                raise ProjectionError("unsupported")
            _rule(props["rrule"][0]["value"])
        evidence.append({"uid": uid, "start": child["start"], "end": child["end"],
                         "quote": content[child["start"]:child["end"]].decode("utf-8"),
                         "tzids": sorted({value for p in child["props"] for key, value in p["params"] if key == "tzid"})})
    if not evidence or any(row["uid"] not in masters for row in evidence):
        raise ProjectionError("unsupported")
    return evidence


def _identity_year(prop):
    local = datetime.strptime(prop["value"].rstrip("Z"), "%Y%m%dT%H%M%S")
    if not 2000 <= local.year <= 2100:
        raise ProjectionError("temporal")
    # A datetime offset is strictly less than 24 hours. Only these civil dates
    # can cross the supported UTC year edges. Resolve them from the reviewed
    # package's actual TZif bytes, without using the host's system tzdb.
    boundary = (local.year, local.month, local.day) in {(2000, 1, 1), (2100, 12, 31)}
    if not boundary or not prop["params"]:
        return
    key = prop["params"][0][1]
    try:
        with (_TZDATA / "zones").open("rb") as source:
            names = source.read(32769)
        if len(names) > 32768:
            raise ProjectionError("unavailable")
        if key not in names.decode("utf-8").splitlines():
            raise ProjectionError("temporal")
        path = _TZDATA / "zoneinfo" / key
        if not path.resolve().is_relative_to((_TZDATA / "zoneinfo").resolve()):
            raise ProjectionError("unavailable")
        with path.open("rb") as source:
            data = source.read(65537)
        if len(data) > 65536:
            raise ProjectionError("unavailable")
        zone = ZoneInfo.from_file(io.BytesIO(data), key=key)
        year = local.replace(tzinfo=zone).astimezone(timezone.utc).year
    except ProjectionError:
        raise
    except (OSError, UnicodeError, ValueError):
        raise ProjectionError("unavailable") from None
    if not 2000 <= year <= 2100:
        raise ProjectionError("temporal")


def _date_property(prop, multiple=False):
    params = prop["params"]
    if len(params) > 1 or (params and params[0][0] != "tzid"):
        raise ProjectionError("unsupported")
    if params and (len(params[0][1]) > 100 or not re.fullmatch(r"[A-Za-z0-9_+-]+(?:/[A-Za-z0-9_+-]+)*", params[0][1])):
        raise ProjectionError("unsupported")
    values = prop["value"].split(",") if multiple else [prop["value"]]
    if len(values) > 64:
        raise ProjectionError("unsupported")
    for value in values:
        pattern = r"[0-9]{8}T[0-9]{6}" + ("" if params else "Z")
        if not re.fullmatch(pattern, value):
            raise ProjectionError("unsupported")
        try:
            datetime.strptime(value.rstrip("Z"), "%Y%m%dT%H%M%S")
        except ValueError:
            raise ProjectionError("temporal") from None


def _rule(value):
    parts = {}
    if len(value) > 256:
        raise ProjectionError("unsupported")
    for item in value.split(";"):
        key, sep, raw = item.partition("=")
        if not sep or key in parts:
            raise ProjectionError("unsupported")
        parts[key] = raw
    if (parts.get("FREQ") not in {"DAILY", "WEEKLY", "MONTHLY", "YEARLY"}
            or set(parts) - {"FREQ", "INTERVAL", "COUNT", "UNTIL", "BYDAY", "BYMONTHDAY", "BYMONTH", "BYSETPOS", "WKST"}
            or {"COUNT", "UNTIL"} <= set(parts)):
        raise ProjectionError("unsupported")
    for key, low, high in (("INTERVAL", 1, 366), ("COUNT", 1, 1000)):
        if key in parts and (not re.fullmatch(r"[0-9]{1,4}", parts[key]) or not low <= int(parts[key]) <= high):
            raise ProjectionError("unsupported")
    if "UNTIL" in parts:
        _date_property({"params": (), "value": parts["UNTIL"]})
    if "WKST" in parts and parts["WKST"] not in _DAYS:
        raise ProjectionError("unsupported")
    if (parts["FREQ"] == "WEEKLY" and "BYMONTHDAY" in parts
            or "BYSETPOS" in parts and not ({"BYDAY", "BYMONTHDAY", "BYMONTH"} & set(parts))):
        raise ProjectionError("unsupported")
    for key in ("BYMONTH", "BYMONTHDAY", "BYSETPOS", "BYDAY"):
        if key not in parts:
            continue
        values = parts[key].split(",")
        if not 1 <= len(values) <= 31:
            raise ProjectionError("unsupported")
        for item in values:
            if key == "BYDAY":
                valid = bool(re.fullmatch(r"(?:[+-]?[1-5])?(?:MO|TU|WE|TH|FR|SA|SU)", item))
                if parts["FREQ"] in {"DAILY", "WEEKLY"} and item not in _DAYS:
                    valid = False
            else:
                cap = {"BYMONTH": 12, "BYMONTHDAY": 31, "BYSETPOS": 366}[key]
                valid = bool(re.fullmatch(r"-?[0-9]{1,3}", item)) and 0 < abs(int(item)) <= cap
                if key == "BYMONTH" and item.startswith("-"):
                    valid = False
            if not valid:
                raise ProjectionError("unsupported")


def project_calendar(content, start, end, cancel_event=None):
    """Return inspectable projected data only. No stored admission or actions."""
    evidence = preflight(content, start, end)
    if _cancelled(cancel_event):
        raise ProjectionError("cancel")
    payload = json.dumps({"content": content.decode("utf-8"), "start": start, "end": end,
                          "tzids": sorted({z for e in evidence for z in e["tzids"]})}).encode()
    proc = None
    try:
        with tempfile.TemporaryFile() as input_file, tempfile.TemporaryFile() as output:
            input_file.write(payload)
            input_file.seek(0)
            if _cancelled(cancel_event):
                raise ProjectionError("cancel")
            proc = subprocess.Popen([str(RUNTIME), "-I", str(WORKER)], stdin=input_file,
                stdout=output, stderr=subprocess.DEVNULL, env={"PATH": "/usr/bin:/bin", "LANG": "C"}, shell=False)
            deadline = time.monotonic() + TIMEOUT
            try:
                while proc.poll() is None:
                    if _cancelled(cancel_event):
                        raise ProjectionError("cancel")
                    if time.monotonic() >= deadline:
                        raise ProjectionError("timeout")
                    if os.fstat(output.fileno()).st_size > OUTPUT_CAP:
                        raise ProjectionError("output")
                    try:
                        proc.wait(timeout=0.03)
                    except subprocess.TimeoutExpired:
                        pass
            finally:
                if not _reap(proc):
                    raise ProjectionError("unavailable")
            if _cancelled(cancel_event):
                raise ProjectionError("cancel")
            if proc.returncode != 0:
                raise ProjectionError("unavailable")
            output.seek(0)
            raw = output.read(OUTPUT_CAP + 1)
    except OSError:
        raise ProjectionError("unavailable") from None
    if not raw or len(raw) > OUTPUT_CAP:
        raise ProjectionError("output")
    try:
        result = json.loads(raw)
    except (ValueError, UnicodeError):
        raise ProjectionError("output") from None
    if (type(result) is dict and set(result) == {"status", "reason"}
            and result["status"] == "projection-refused" and type(result["reason"]) is str
            and result["reason"] in {"unavailable", "projection-bound", "temporal"}):
        raise ProjectionError(result["reason"])
    _validate_result(result, evidence, start, end)
    result.update({"input_hash": hashlib.sha256(content).hexdigest(), "evidence": evidence,
                   "window_start": start, "window_end": end, "schedule_eligible": False})
    return result


def _reap(proc):
    """Do not report cancellation/timeout as settled if the child is still live."""
    try:
        if proc.poll() is not None:
            return True
    except OSError:
        return False
    try:
        proc.kill()
    except OSError:
        pass
    try:
        proc.wait(timeout=1)
        return proc.poll() is not None
    except (OSError, subprocess.TimeoutExpired):
        return False


def _validate_result(result, evidence, start, end):
    if type(result) is not dict or set(result) != {"status", "occurrences", "omitted"}:
        raise ProjectionError("output")
    if result["status"] != "projection-preview" or type(result["occurrences"]) is not list or len(result["occurrences"]) > 100:
        raise ProjectionError("output")
    if type(result["omitted"]) is not list or len(result["omitted"]) + len(result["occurrences"]) > 100:
        raise ProjectionError("output")
    uids = {row["uid"] for row in evidence}
    seen = set()
    for row, omitted in [(r, False) for r in result["occurrences"]] + [(r, True) for r in result["omitted"]]:
        fields = {"uid", "original_start", "start", "end", "summary", "status", "nominal_seconds", "elapsed_seconds", "temporal_review"}
        if omitted:
            fields.add("reason")
        if type(row) is not dict or set(row) != fields:
            raise ProjectionError("output")
        if (type(row["uid"]) is not str or row["uid"] not in uids or type(row["summary"]) is not str):
            raise ProjectionError("output")
        try:
            if len(row["summary"].encode("utf-8")) > 512:
                raise ProjectionError("output")
        except UnicodeError:
            raise ProjectionError("output") from None
        try:
            a, z, original = (_instant(row[k]) for k in ("start", "end", "original_start"))
        except ProjectionError:
            raise ProjectionError("output") from None
        key = (row["uid"], original)
        if key in seen:
            raise ProjectionError("output")
        seen.add(key)
        if (type(row["status"]) is not str or row["status"] not in {"", "TENTATIVE", "CONFIRMED", "CANCELLED"}
                or type(row["nominal_seconds"]) is not int or not 0 < row["nominal_seconds"] <= 604800
                or type(row["elapsed_seconds"]) is not int or row["elapsed_seconds"] != int((z-a).total_seconds())
                or type(row["temporal_review"]) is not bool
                or row["temporal_review"] != (row["nominal_seconds"] != row["elapsed_seconds"])):
            raise ProjectionError("output")
        if not omitted and (z <= a or z <= _instant(start) or a >= _instant(end) or row["status"] == "CANCELLED"):
            raise ProjectionError("output")
        if omitted and (type(row["reason"]) is not str or row["reason"] not in {"cancelled", "nonpositive-interval"}
                or (row["reason"] == "cancelled" and row["status"] != "CANCELLED")
                or (row["reason"] == "nonpositive-interval" and (z > a or row["status"] == "CANCELLED"))):
            raise ProjectionError("output")
