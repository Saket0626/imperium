"""Verify one explicit quote inside a decoded Gmail part.

The caller supplies the citation and the quote. This module does not search
the message, assign a role, or open a store. Matching the supplied snapshot
does not prove that a grant is still active.
"""

from __future__ import annotations

import hashlib
import uuid

from .broker import SourceSnapshot
from .gmail_message import INPUT_CAP, decode_gmail_message


BASIS = "gmail-decoded-part-v1"
OFFSET_BASIS = "decoded-utf8-bytes"
REVISION = "selected-gmail-message-v1"
QUOTE_CAP = 768

_KEYS = frozenset({
    "basis", "source_id", "revision", "grant_generation", "store_epoch",
    "resource_sha256", "part_path", "decoded_sha256", "quote_start",
    "quote_end", "offset_basis",
})
_HEX = frozenset("0123456789abcdef")
_SUCCESS = frozenset({"status", "quote", "part"})
_PART = frozenset({
    "path", "decoded_sha256", "quote_start", "quote_end", "api_part_id",
})


def validate_gmail_citation(snapshot, citation, quote):
    """Return the verified quote and part provenance, or a closed refusal."""
    if type(snapshot) is not SourceSnapshot or type(snapshot.content) is not bytes:
        return _refused("snapshot")
    if not 1 <= len(snapshot.content) <= INPUT_CAP:
        return _refused("bounds")
    reason = _snapshot_reason(snapshot)
    if reason is not None:
        return _refused(reason)
    if type(citation) is not dict or set(citation) != _KEYS:
        return _refused("citation")
    reason = _citation_reason(citation, snapshot)
    if reason is not None:
        return _refused(reason)
    raw, reason = _quote_bytes(quote)
    if reason is not None:
        return _refused(reason)
    decoded = decode_gmail_message(snapshot.content)
    if (type(decoded) is not dict or decoded.get("status") != "gmail-message"
            or decoded.get("coverage") != "complete"):
        return _refused("coverage")
    if decoded.get("resource_sha256") != snapshot.sha256:
        return _refused("hash")
    texts = decoded.get("texts")
    if type(texts) is not list:
        return _refused("coverage")
    paths = []
    matches = []
    for row in texts:
        if type(row) is not dict or type(row.get("path")) is not str:
            return _refused("coverage")
        paths.append(row["path"])
        if row["path"] == citation["part_path"]:
            matches.append(row)
    if len(paths) != len(set(paths)) or len(matches) != 1:
        return _refused("path")
    part = matches[0]
    text = part.get("text")
    if type(text) is not str:
        return _refused("path")
    try:
        body = text.encode("utf-8")
    except UnicodeEncodeError:
        return _refused("coverage")
    digest = hashlib.sha256(body).hexdigest()
    if (digest != part.get("decoded_sha256") or digest != citation["decoded_sha256"]
            or part.get("decoded_bytes") != len(body)):
        return _refused("hash")
    start = citation["quote_start"]
    end = citation["quote_end"]
    if not (0 <= start < end <= len(body) and end - start == len(raw)):
        return _refused("bounds")
    if body[start:end] != raw or not _boundary(body, start) or not _boundary(body, end):
        return _refused("bounds")
    api_part_id = part.get("part_id")
    if api_part_id is not None and type(api_part_id) is not str:
        return _refused("coverage")
    result = {
        "status": "gmail-citation",
        "quote": quote,
        "part": {
            "path": part["path"],
            "decoded_sha256": digest,
            "quote_start": start,
            "quote_end": end,
            "api_part_id": api_part_id,
        },
    }
    if set(result) != _SUCCESS or set(result["part"]) != _PART:
        return _refused("coverage")
    return result


def _snapshot_reason(snapshot):
    source_id = snapshot.source_id
    if type(source_id) is not str or not source_id.startswith("message:"):
        return "profile"
    identity = source_id[len("message:"):]
    if not _uuid(identity) or snapshot.grant_id != "message-upload:" + identity:
        return "profile"
    if snapshot.revision != REVISION:
        return "profile"
    if type(snapshot.generation) is not int or snapshot.generation < 1:
        return "generation"
    epoch = snapshot.store_epoch
    if type(epoch) is not str or not 1 <= len(epoch) <= 80 or "\x00" in epoch:
        return "epoch"
    digest = snapshot.sha256
    if (type(digest) is not str or len(digest) != 64
            or any(char not in _HEX for char in digest)
            or digest != hashlib.sha256(snapshot.content).hexdigest()):
        return "hash"
    return None


def _citation_reason(citation, snapshot):
    if citation["basis"] != BASIS or citation["offset_basis"] != OFFSET_BASIS:
        return "citation"
    if citation["revision"] != snapshot.revision or citation["source_id"] != snapshot.source_id:
        return "profile"
    generation = citation["grant_generation"]
    if type(generation) is not int or generation != snapshot.generation:
        return "generation"
    if type(citation["store_epoch"]) is not str or citation["store_epoch"] != snapshot.store_epoch:
        return "epoch"
    if citation["resource_sha256"] != snapshot.sha256:
        return "hash"
    path = citation["part_path"]
    if type(path) is not str or not 1 <= len(path) <= 128 or "\x00" in path:
        return "path"
    decoded = citation["decoded_sha256"]
    if (type(decoded) is not str or len(decoded) != 64
            or any(char not in _HEX for char in decoded)):
        return "hash"
    if type(citation["quote_start"]) is not int or type(citation["quote_end"]) is not int:
        return "bounds"
    return None


def _quote_bytes(quote):
    if type(quote) is not str or "\x00" in quote:
        return None, "quote"
    if len(quote) > QUOTE_CAP:
        return None, "bounds"
    try:
        raw = quote.encode("utf-8")
    except UnicodeEncodeError:
        return None, "quote"
    if len(raw) > QUOTE_CAP:
        return None, "bounds"
    if len(raw) < 1:
        return None, "quote"
    return raw, None


def _boundary(body, index):
    try:
        body[:index].decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def _uuid(value):
    try:
        return type(value) is str and str(uuid.UUID(value)) == value
    except (ValueError, AttributeError, TypeError):
        return False


def _refused(reason):
    return {
        "status": "gmail-citation-refused",
        "reason": reason,
        "quote": None,
        "part": None,
    }
