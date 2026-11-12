"""Pure Gmail API v1 message decoder. Synthetic JSON bytes in, records out.

The caller supplies the resource bytes. This module does not connect to Gmail,
read a token, follow an attachment id, load HTML, or write a store. A short
snippet is a separate claim from decoded text/plain. Coverage is complete only
when every retained part was understood.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import re


INPUT_CAP = 65536
DECODED_CAP = 16384
PART_CAP = 32
DEPTH_CAP = 8
JSON_DEPTH_CAP = 32
HEADER_CAP = 32
HEADER_VALUE_CAP = 512
SNIPPET_CAP = 256
LABEL_CAP = 32
INTEGER_DIGIT_CAP = 18

FILE_REASONS = frozenset({
    "input", "encoding", "framing", "bounds", "duplicate-key", "identity",
})
PART_REASONS = frozenset({
    "html", "attachment", "unsupported", "charset", "encoding", "truncated",
    "bounds", "header", "header-bound", "duplicate-header", "internal-date",
    "empty", "raw", "classification", "snippet", "history", "labels",
    "size-estimate", "container-body", "mime-mismatch", "missing-body",
    "missing-payload", "part", "payload", "mime", "body", "part-id", "nesting",
})
_MESSAGE_REASONS = frozenset({
    "internal-date", "raw", "classification", "snippet", "history", "labels",
    "size-estimate",
})
_SINGLETON = frozenset({
    "subject", "from", "to", "cc", "bcc", "date", "message-id", "content-type",
    "content-disposition", "mime-version",
})
_ID = re.compile(r"[A-Za-z0-9_-]{1,64}\Z")
_PART_ID = re.compile(r"[0-9.]{1,32}\Z")
_HEADER_NAME = re.compile(r"[!#$%&'*+.0-9A-Z^_`a-z|~-]{1,78}\Z")
_MEDIA = re.compile(
    r"[a-z0-9][a-z0-9!#$&^_.+-]{0,126}/[a-z0-9][a-z0-9!#$&^_.+-]{0,126}\Z")
_PARAM = re.compile(r"[a-z0-9-]{1,32}\Z")
_TOKEN = re.compile(r"[a-z0-9][a-z0-9!#$&^_.+-]{0,126}\Z")
_B64 = re.compile(r"[A-Za-z0-9_-]*\Z")
_DIGITS = frozenset("0123456789")


class _Stop(Exception):
    def __init__(self, reason):
        self.reason = reason


def decode_gmail_message(content):
    """Decode one synthetic users.messages resource. Refusal returns no text."""
    if type(content) is not bytes:
        return _refused("input", None, None)
    if len(content) > INPUT_CAP:
        return _refused("bounds", None, len(content))
    digest = hashlib.sha256(content).hexdigest()
    try:
        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError:
            raise _Stop("encoding")
        # JSON framing permits only these four whitespace characters. Preserve
        # original bytes/hash/count and parse the original text, never a
        # normalized resource or a stripped body/quote.
        framed = text.strip(" \t\r\n")
        if not framed.startswith("{") or not framed.endswith("}"):
            raise _Stop("framing")
        scanned = _json_scan(text)
        if scanned is not None:
            raise _Stop(scanned)
        try:
            parsed = json.loads(text, object_pairs_hook=_pairs)
        except _Stop:
            raise
        except (RecursionError, json.JSONDecodeError, ValueError):
            raise _Stop("framing")
        if type(parsed) is not dict:
            raise _Stop("framing")
        if not _ident(parsed.get("id")) or not _ident(parsed.get("threadId")):
            raise _Stop("identity")
        state = _decode_object(parsed)
    except _Stop as stopped:
        return _refused(stopped.reason, digest, len(content))
    except UnicodeError:
        return _refused("encoding", digest, len(content))
    except (ValueError, OverflowError, RecursionError):
        return _refused("framing", digest, len(content))
    coverage = "complete" if not state["unparsed"] else "partial"
    return {
        "status": "gmail-message",
        "coverage": coverage,
        "reason": None,
        "resource_sha256": digest,
        "resource_bytes": len(content),
        "id": parsed["id"],
        "thread_id": parsed["threadId"],
        "internal_date": state["internal_date"],
        "history_id": state["history_id"],
        "label_ids": state["label_ids"],
        "snippet": state["snippet"],
        "size_estimate": state["size_estimate"],
        "headers": state["headers"],
        "texts": state["texts"],
        "unparsed": state["unparsed"],
    }


def _refused(reason, digest, size):
    if reason not in FILE_REASONS:
        reason = "framing"
    return {
        "status": "gmail-refused",
        "coverage": "refused",
        "reason": reason,
        "resource_sha256": digest,
        "resource_bytes": size,
        "id": None,
        "thread_id": None,
        "internal_date": None,
        "history_id": None,
        "label_ids": [],
        "snippet": None,
        "size_estimate": None,
        "headers": [],
        "texts": [],
        "unparsed": [],
    }


def _pairs(pairs):
    found = {}
    for key, value in pairs:
        if type(key) is not str or key in found:
            raise _Stop("duplicate-key")
        found[key] = value
    return found


def _decode_object(parsed):
    state = {
        "count": 0,
        "decoded_left": DECODED_CAP,
        "unparsed": [],
        "texts": [],
        "headers": [],
        "internal_date": None,
        "history_id": None,
        "label_ids": [],
        "snippet": None,
        "size_estimate": None,
    }
    _claims(parsed, state)
    if "payload" not in parsed:
        _note(state, "payload", "missing-payload")
    else:
        _walk(parsed.get("payload"), 0, "payload", state)
    part_rows = [row for row in state["unparsed"]
                 if row["reason"] not in _MESSAGE_REASONS]
    if not state["texts"] and not part_rows:
        _note(state, "payload", "empty")
    return state


def _json_scan(text):
    """Return a file reason when nesting or a JSON literal is outside the cap."""
    depth = 0
    quoted = False
    escape = False
    index = 0
    length = len(text)
    while index < length:
        char = text[index]
        if quoted:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == '"':
                quoted = False
            index += 1
            continue
        if char == '"':
            quoted = True
            index += 1
            continue
        if char in "{[":
            depth += 1
            if depth > JSON_DEPTH_CAP:
                return "bounds"
            index += 1
            continue
        if char in "}]":
            depth -= 1
            if depth < 0:
                return "framing"
            index += 1
            continue
        if char == "-" or "0" <= char <= "9":
            start = index
            if char == "-":
                index += 1
                if index >= length or not ("0" <= text[index] <= "9"):
                    return "framing"
            digit_start = index
            while index < length and "0" <= text[index] <= "9":
                index += 1
            if index - digit_start > INTEGER_DIGIT_CAP:
                return "bounds"
            if index < length and text[index] in ".eE":
                if text[index] == ".":
                    index += 1
                    while index < length and "0" <= text[index] <= "9":
                        index += 1
                if index < length and text[index] in "eE":
                    index += 1
                    if index < length and text[index] in "+-":
                        index += 1
                    exponent = index
                    while index < length and "0" <= text[index] <= "9":
                        index += 1
                    if index == exponent:
                        return "framing"
                if index - start > 32:
                    return "bounds"
                try:
                    value = float(text[start:index])
                except ValueError:
                    return "framing"
                if value != value or value == float("inf") or value == float("-inf"):
                    return "framing"
            continue
        if char.isalpha():
            end = index + 1
            while end < length and text[end].isalpha():
                end += 1
            if text[index:end] not in ("true", "false", "null"):
                return "framing"
            index = end
            continue
        index += 1
    return None


def _utf8(value):
    try:
        return value.encode("utf-8")
    except UnicodeEncodeError:
        return None


def _ascii_digits(value, limit):
    return (type(value) is str and 1 <= len(value) <= limit
            and all(char in _DIGITS for char in value))


def _ident(value):
    return type(value) is str and _ID.fullmatch(value) is not None


def _note(state, path, reason, mime=None, part_id=None):
    if reason not in PART_REASONS:
        reason = "part"
    state["unparsed"].append({
        "path": path,
        "reason": reason,
        "mime_type": mime,
        "part_id": part_id,
    })


def _claims(message, state):
    state["internal_date"] = _internal_date(message, state)
    state["history_id"] = _history(message, state)
    state["label_ids"] = _labels(message, state)
    state["snippet"] = _snippet(message, state)
    state["size_estimate"] = _size_estimate(message, state)
    if "raw" in message:
        _note(state, "message", "raw")
    if "classificationLabelValues" in message:
        _note(state, "message", "classification")


def _internal_date(message, state):
    if "internalDate" not in message:
        _note(state, "message", "internal-date")
        return None
    value = message["internalDate"]
    if not _ascii_digits(value, 13):
        _note(state, "message", "internal-date")
        return None
    return {"text": value, "milliseconds": int(value), "basis": "unspecified"}


def _history(message, state):
    if "historyId" not in message:
        return None
    value = message["historyId"]
    if _ascii_digits(value, 20):
        return value
    _note(state, "message", "history")
    return None


def _labels(message, state):
    if "labelIds" not in message:
        return []
    value = message["labelIds"]
    if type(value) is list and len(value) <= LABEL_CAP and all(_ident(item) for item in value):
        return list(value)
    _note(state, "message", "labels")
    return []


def _snippet(message, state):
    if "snippet" not in message:
        return None
    value = message["snippet"]
    encoded = _utf8(value) if type(value) is str else None
    if encoded is not None and len(encoded) <= SNIPPET_CAP:
        return value
    _note(state, "message", "snippet")
    return None


def _size_estimate(message, state):
    if "sizeEstimate" not in message:
        return None
    value = message["sizeEstimate"]
    if type(value) is int and 0 <= value <= 2147483647:
        return value
    _note(state, "message", "size-estimate")
    return None


def _walk(node, depth, path, state):
    if depth > DEPTH_CAP or state["count"] >= PART_CAP:
        _note(state, path, "bounds")
        return
    state["count"] += 1
    if type(node) is not dict:
        _note(state, path, "payload" if path == "payload" else "part")
        return
    part_id = _part_id(node, path, state)
    headers, content_type_blocked, disposition_blocked = _headers(node, path, state)
    if path == "payload":
        state["headers"] = [dict(item) for item in headers]
    parsed = _split_type(node.get("mimeType")) if "mimeType" in node else None
    if parsed is None:
        _note(state, path, "mime", None, part_id)
        return
    media, mime_params = parsed
    if _attached(node, path, state, media, part_id, headers, disposition_blocked):
        return
    if media.startswith("multipart/"):
        _container(node, depth, path, state, media, part_id)
        return
    if "parts" in node:
        _note(state, path, "nesting", media, part_id)
        return
    if media == "text/html":
        _note(state, path, "html", media, part_id)
        return
    if media != "text/plain":
        _note(state, path, "unsupported", media, part_id)
        return
    header_params = _header_type(headers, content_type_blocked, path, state, media, part_id)
    if header_params is False:
        return
    _plain(node, path, state, media, part_id, headers, mime_params, header_params)


def _part_id(node, path, state):
    if "partId" not in node:
        return None
    value = node["partId"]
    if type(value) is str and _PART_ID.fullmatch(value) is not None:
        return value
    _note(state, path, "part-id")
    return None


def _headers(node, path, state):
    if "headers" not in node:
        return [], False, False
    raw = node["headers"]
    if type(raw) is not list:
        _note(state, path, "header")
        return [], True, True
    kept = []
    counts = {}
    blocked = False
    disposition_blocked = False
    overflow = False
    for index, item in enumerate(raw):
        if index >= HEADER_CAP:
            overflow = True
            break
        header = _one_header(item, path, state)
        if header is None:
            item_name = _item_name(item)
            if item_name == "content-type":
                blocked = True
            if item_name == "content-disposition":
                disposition_blocked = True
            continue
        kept.append(header)
        name = header["name"].lower()
        counts[name] = counts.get(name, 0) + 1
    if overflow:
        _note(state, path, "header-bound")
        blocked = True
        disposition_blocked = True
    duplicated = False
    for name, count in counts.items():
        if name in _SINGLETON and count > 1:
            duplicated = True
            if name == "content-type":
                blocked = True
            if name == "content-disposition":
                disposition_blocked = True
    if duplicated:
        _note(state, path, "duplicate-header")
    return kept, blocked, disposition_blocked


def _item_name(item):
    if type(item) is not dict:
        return ""
    name = item.get("name")
    if type(name) is not str:
        return ""
    return name.lower()


def _one_header(item, path, state):
    if type(item) is not dict:
        _note(state, path, "header")
        return None
    name = item.get("name")
    value = item.get("value")
    if (type(name) is not str or type(value) is not str
            or _HEADER_NAME.fullmatch(name) is None):
        _note(state, path, "header")
        return None
    if "\r" in value or "\n" in value or "\x00" in value:
        _note(state, path, "header")
        return None
    encoded = _utf8(value)
    if encoded is None:
        _note(state, path, "header")
        return None
    if len(encoded) > HEADER_VALUE_CAP:
        _note(state, path, "header-bound")
        return None
    digest = hashlib.sha256(name.encode("ascii") + b"\0" + encoded).hexdigest()
    return {"name": name, "value": value, "sha256": digest}


def _header_type(headers, blocked, path, state, media, part_id):
    if blocked:
        return False
    found = [item for item in headers if item["name"].lower() == "content-type"]
    if not found:
        return None
    if len(found) != 1:
        return False
    parsed = _split_type(found[0]["value"])
    if parsed is None:
        _note(state, path, "charset", media, part_id)
        return False
    header_media, params = parsed
    if header_media != media:
        _note(state, path, "mime-mismatch", media, part_id)
        return False
    return params


def _attached(node, path, state, media, part_id, headers, disposition_blocked):
    filename = node.get("filename") if "filename" in node else ""
    if "filename" in node and type(node.get("filename")) is not str:
        _note(state, path, "body", media, part_id)
        return True
    body = node.get("body") if "body" in node else None
    external = False
    if type(body) is dict and "attachmentId" in body:
        token = body["attachmentId"]
        if type(token) is not str:
            _note(state, path, "body", media, part_id)
            return True
        external = token != ""
    named = type(filename) is str and filename != ""
    if named or external or _disposition_blocks(headers, disposition_blocked):
        _note(state, path, "attachment", media, part_id)
        return True
    return False


def _disposition_blocks(headers, blocked):
    if blocked:
        return True
    found = [item for item in headers if item["name"].lower() == "content-disposition"]
    if len(found) != 1:
        return len(found) > 0
    return _disposition_type(found[0]["value"]) != "inline"


def _disposition_type(value):
    if type(value) is not str or len(value) > 256 or "\r" in value or "\n" in value:
        return None
    token = value.split(";", 1)[0].strip().lower()
    if _TOKEN.fullmatch(token) is None:
        return None
    return token


def _container(node, depth, path, state, media, part_id):
    body = node.get("body") if "body" in node else None
    if type(body) is dict and type(body.get("data")) is str and body.get("data") != "":
        _note(state, path, "container-body", media, part_id)
    elif "body" in node and type(body) is not dict:
        _note(state, path, "body", media, part_id)
    _children(node, depth, path, state)


def _children(node, depth, path, state):
    if "parts" not in node:
        return
    parts = node["parts"]
    if type(parts) is not list:
        _note(state, path, "part")
        return
    noted = False
    for index, child in enumerate(parts):
        child_path = path + "/" + str(index)
        if depth + 1 > DEPTH_CAP or state["count"] >= PART_CAP:
            if not noted:
                _note(state, child_path, "bounds")
                noted = True
            continue
        _walk(child, depth + 1, child_path, state)


def _plain(node, path, state, media, part_id, headers, mime_params, header_params):
    body = node.get("body") if "body" in node else None
    if body is None:
        _note(state, path, "missing-body", media, part_id)
        return
    if type(body) is not dict:
        _note(state, path, "body", media, part_id)
        return
    if "data" not in body:
        _note(state, path, "missing-body", media, part_id)
        return
    data = body["data"]
    if type(data) is not str:
        _note(state, path, "body", media, part_id)
        return
    raw = _b64(data)
    if raw is None:
        _note(state, path, "encoding", media, part_id)
        return
    size_claim = None
    if "size" in body:
        size = body["size"]
        if type(size) is not int or size != len(raw):
            _note(state, path, "truncated" if type(size) is int else "body", media, part_id)
            return
        size_claim = size
    charset = _charset(mime_params, header_params)
    if charset is None:
        _note(state, path, "charset", media, part_id)
        return
    if charset == "us-ascii":
        if any(byte >= 128 for byte in raw):
            _note(state, path, "charset", media, part_id)
            return
        text = raw.decode("ascii")
    else:
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            _note(state, path, "charset", media, part_id)
            return
    if len(raw) > state["decoded_left"]:
        _note(state, path, "bounds", media, part_id)
        return
    state["decoded_left"] -= len(raw)
    state["texts"].append({
        "path": path,
        "part_id": part_id,
        "mime_type": media,
        "charset": charset,
        "text": text,
        "decoded_sha256": hashlib.sha256(raw).hexdigest(),
        "decoded_bytes": len(raw),
        "size_claim": size_claim,
        "headers": [dict(item) for item in headers],
    })


def _charset(mime_params, header_params):
    left = mime_params.get("charset")
    right = None if header_params is None else header_params.get("charset")
    if left is not None and right is not None and left.lower() != right.lower():
        return None
    chosen = right if right is not None else left
    if chosen is None:
        return "utf-8"
    token = chosen.lower()
    if token in ("utf-8", "utf8"):
        return "utf-8"
    if token in ("us-ascii", "ascii"):
        return "us-ascii"
    return None


def _split_type(value):
    if type(value) is not str or len(value) > 256 or "\r" in value or "\n" in value:
        return None
    pieces = value.split(";")
    media = pieces[0].strip().lower()
    if _MEDIA.fullmatch(media) is None:
        return None
    params = {}
    for piece in pieces[1:]:
        if "=" not in piece:
            return None
        name, _, raw = piece.partition("=")
        name = name.strip().lower()
        raw = raw.strip()
        if _PARAM.fullmatch(name) is None or name in params or len(raw) > 64:
            return None
        if raw.startswith('"'):
            if len(raw) < 2 or not raw.endswith('"') or '"' in raw[1:-1]:
                return None
            raw = raw[1:-1]
        if raw == "" or any(char in raw for char in "\r\n\\"):
            return None
        params[name] = raw
    return media, params


def _b64(text):
    if _B64.fullmatch(text) is None or len(text) % 4 == 1:
        return None
    pad = "=" * ((4 - len(text) % 4) % 4)
    try:
        raw = base64.urlsafe_b64decode((text + pad).encode("ascii"))
    except (binascii.Error, ValueError):
        return None
    again = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    if again != text:
        return None
    return raw
