"""Closed synthetic planner profile plan-conditional-v1.

The broker admits grant and current revision. This module checks the supplied
bytes, their SHA-256, UTF-8 well-formedness, and byte-span boundaries. It does
not normalize, strip a BOM, or infer a calendar fact. A supported value is the
fixture token selected by an encoded condition branch.
"""

from __future__ import annotations

import hashlib
import re

SOURCE_CAP = 65536
SPAN_CAP = 4096
OFFSET_BASIS = "utf8-bytes"
_ID = re.compile(r"[A-Za-z0-9_-]{1,64}\Z")
_APPLY = "apply-override"
_KEEP = "keep-baseline"


def plan_fixture(
    content: bytes,
    *,
    source_id: str,
    revision: str,
    expected_sha256: str,
    start: int,
    end: int,
    offset_basis: str = OFFSET_BASIS,
) -> dict:
    citation = _citation(source_id, revision, "", start, end, offset_basis)
    if not isinstance(content, bytes):
        return _result("invalid-citation", None, "not-bytes", citation)
    if offset_basis != OFFSET_BASIS:
        return _result("invalid-citation", None, "unknown-basis", citation)
    if not isinstance(source_id, str) or not isinstance(revision, str):
        return _result("invalid-citation", None, "bad-identity", citation)
    if not isinstance(expected_sha256, str):
        return _result("invalid-citation", None, "bad-hash", citation)
    if not _plain_int(start) or not _plain_int(end):
        return _result("invalid-citation", None, "bad-bounds", citation)
    if len(content) > SOURCE_CAP:
        return _result("invalid-citation", None, "source-too-large", citation)
    if start < 0 or end < 0 or start > end:
        return _result("invalid-citation", None, "bad-bounds", citation)
    if end - start > SPAN_CAP:
        return _result("invalid-citation", None, "span-too-large", citation)

    digest = hashlib.sha256(content).hexdigest()
    citation = _citation(source_id, revision, digest, start, end, offset_basis)
    if digest != expected_sha256:
        return _result("invalid-citation", None, "hash-mismatch", citation)
    if end > len(content):
        return _result("invalid-citation", None, "bad-bounds", citation)
    try:
        content.decode("utf-8")
    except UnicodeDecodeError:
        return _result("invalid-citation", None, "ill-formed-utf8", citation)
    if not _boundary(content, start) or not _boundary(content, end):
        return _result("invalid-citation", None, "utf8-boundary", citation)
    if start == end:
        reason = "empty-source" if len(content) == 0 else "empty-selection"
        return _result("unparsed", None, reason, citation)

    try:
        text = content[start:end].decode("utf-8")
    except UnicodeDecodeError:
        return _result("invalid-citation", None, "ill-formed-utf8", citation)
    status, value, reason = _parse_profile(text)
    return _result(status, value, reason, citation)


def _parse_profile(text: str) -> tuple[str, str | None, str]:
    lines = _split_lines(text)
    if lines is None:
        return "unparsed", None, "unrecognized-wording"
    fields: dict[str, str] = {}
    labels: list[str] = []
    for line in lines:
        label, sep, token = line.partition(":")
        if sep != ":" or label in fields:
            return "unparsed", None, "unrecognized-wording"
        fields[label] = token
        labels.append(label)
    if "baseline" not in fields or "override" not in fields:
        return "unparsed", None, "unrecognized-wording"
    if not _ID.fullmatch(fields["baseline"]) or not _ID.fullmatch(fields["override"]):
        return "unparsed", None, "unrecognized-wording"
    if "condition" in fields:
        if labels != ["baseline", "condition", "override"]:
            return "unparsed", None, "unrecognized-wording"
        token = fields["condition"]
        if token == "":
            return "conditional-incomplete", None, "missing-condition"
        if not _ID.fullmatch(token):
            return "unparsed", None, "unrecognized-wording"
        if token == _APPLY:
            return "supported", fields["override"], _APPLY
        if token == _KEEP:
            return "supported", fields["baseline"], _KEEP
        return "conditional-incomplete", None, "unknown-condition"
    if labels != ["baseline", "override"]:
        return "unparsed", None, "unrecognized-wording"
    return "conditional-incomplete", None, "missing-condition"


def _split_lines(text: str) -> list[str] | None:
    """Accept LF or CRLF, including one optional final break.

    A bare CR is not a line ending. This inspects a decoded copy; the hash
    stays on the original bytes.
    """
    if "\r" in text.replace("\r\n", ""):
        return None
    if text.endswith("\r\n"):
        body = text[:-2]
    elif text.endswith("\n"):
        body = text[:-1]
    else:
        body = text
    if body == "":
        return []
    lines: list[str] = []
    for part in body.split("\n"):
        if part.endswith("\r"):
            part = part[:-1]
        lines.append(part)
    return lines


def _boundary(content: bytes, offset: int) -> bool:
    if offset == 0 or offset == len(content):
        return True
    return (content[offset] & 0xC0) != 0x80


def _plain_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _citation(
    source_id: object,
    revision: object,
    digest: str,
    start: object,
    end: object,
    offset_basis: object,
) -> dict:
    return {
        "source_id": source_id if isinstance(source_id, str) else "",
        "revision": revision if isinstance(revision, str) else "",
        "sha256": digest,
        "start": start if _plain_int(start) else None,
        "end": end if _plain_int(end) else None,
        "offset_basis": offset_basis if isinstance(offset_basis, str) else "",
    }


def _result(status: str, value: str | None, reason: str, citation: dict) -> dict:
    return {
        "status": status,
        "value": value,
        "reason": reason,
        "citation": citation,
    }
