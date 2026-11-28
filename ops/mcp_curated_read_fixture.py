"""Restricted MCP feasibility probe. Loopback synthetic fixture only; not a provider.

No external endpoint, credentials, model discovery, subprocess, SSE, or write
tool. The concrete pinned manifest demonstrates a read boundary, not general
MCP compatibility or an owner connection.
"""

from dataclasses import dataclass
from hashlib import sha256
import http.client
import json
import time
from typing import Callable


VERSION = "2025-11-25"
MAX_JSON = 24 * 1024
FIXTURE_SERVER = {"name": "vance-curated-reference-fixture", "version": "1"}
KEY = "synthetic-reference-01"
TOOL = {
    "name": "read_reference_metadata",
    "inputSchema": {
        "type": "object",
        "properties": {"key": {"type": "string", "enum": [KEY]}},
        "required": ["key"],
        "additionalProperties": False,
    },
    "outputSchema": {
        "type": "object",
        "properties": {
            "key": {"type": "string", "enum": [KEY]},
            "title": {"type": "string", "maxLength": 120},
            "revision": {"type": "integer", "minimum": 1, "maximum": 9999},
        },
        "required": ["key", "title", "revision"],
        "additionalProperties": False,
    },
    "annotations": {"readOnlyHint": True},
}


class FixtureProtocolError(ValueError):
    """Closed error without provider response or private content."""


def _fail():
    raise FixtureProtocolError("curated MCP fixture refused")


def _encoded(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode()


def _object(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            _fail()
        value[key] = item
    return value


def _parsed(payload):
    try:
        return json.loads(payload.decode("utf-8"), object_pairs_hook=_object, parse_constant=lambda _: _fail())
    except (UnicodeError, ValueError, RecursionError):
        _fail()


def _exact(actual, expected):
    # Python's bool == int must not turn type drift into accepted metadata.
    if _encoded(actual) != _encoded(expected):
        _fail()


MANIFEST_SHA256 = sha256(_encoded(TOOL)).hexdigest()


@dataclass(frozen=True)
class FixtureReceipt:
    key: str
    title: str
    revision: int
    manifest_sha256: str
    evidence: str = "loopback-synthetic-mcp-read-only"


def read_metadata(port: int, current: Callable[[], bool], *, budget: float = 4.0) -> FixtureReceipt:
    """Make exactly four fixed HTTP POSTs with explicit current-session guard.

    The only destination is the calling test's literal loopback port and fixed
    path. The port is not accepted from a model, client UI, URL or remote data.
    This probe deliberately rejects stateful/SSE servers rather than negotiating
    a broader capability. No retry/reconnect, discovery or alternative path.
    """
    if (type(port) is not int or not 1024 <= port <= 65535
            or type(budget) not in (int, float) or not 0 < budget <= 5):
        _fail()
    deadline = time.monotonic() + budget

    def check():
        if current() is not True or time.monotonic() >= deadline:
            _fail()

    def post(method, params, request_id=None):
        check()
        packet = {"jsonrpc": "2.0", "method": method, "params": params}
        if request_id is not None:
            packet["id"] = request_id
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        if method != "initialize":
            headers["MCP-Protocol-Version"] = VERSION
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            _fail()
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=min(1.0, remaining))
        try:
            conn.request("POST", "/mcp", body=_encoded(packet), headers=headers)
            response = conn.getresponse()
            check()
            length_header = response.headers.get_all("Content-Length", [])
            if (
                len(length_header) != 1
                or not length_header[0].isascii()
                or not length_header[0].isdecimal()
                or response.headers.get("Mcp-Session-Id") is not None
                or response.headers.get("Transfer-Encoding") is not None
                or response.headers.get("Content-Encoding") is not None
                or int(length_header[0]) > MAX_JSON
            ):
                _fail()
            declared = int(length_header[0])
            if request_id is None:
                if response.status != 202 or declared != 0:
                    _fail()
                check()
                return None
            if response.status != 200 or response.headers.get_all("Content-Type") != ["application/json"]:
                _fail()
            body = bytearray()
            while len(body) < declared:
                check()
                if conn.sock:
                    conn.sock.settimeout(min(1.0, max(0.001, deadline - time.monotonic())))
                block = response.read1(min(4096, declared - len(body)))
                if not block:
                    _fail()
                body.extend(block)
            check()
            parsed = _parsed(body)
            if (
                type(parsed) is not dict
                or set(parsed) != {"jsonrpc", "id", "result"}
                or parsed["jsonrpc"] != "2.0"
                or type(parsed["id"]) is not int
                or parsed["id"] != request_id
            ):
                _fail()
            return parsed["result"]
        except (OSError, http.client.HTTPException):
            _fail()
        finally:
            conn.close()

    initial = post(
        "initialize", {"protocolVersion": VERSION, "capabilities": {},
                       "clientInfo": {"name": "vance-curated-fixture", "version": "1"}}, 1,
    )
    _exact(initial, {"protocolVersion": VERSION, "capabilities": {"tools": {"listChanged": False}},
                     "serverInfo": FIXTURE_SERVER})
    post("notifications/initialized", {}, None)
    _exact(post("tools/list", {}, 2), {"tools": [TOOL]})
    result = post("tools/call", {"name": TOOL["name"], "arguments": {"key": KEY}}, 3)
    if type(result) is not dict or set(result) != {"content", "structuredContent", "isError"}:
        _fail()
    if result["isError"] is not False:
        _fail()
    metadata = result["structuredContent"]
    if type(metadata) is not dict or set(metadata) != {"key", "title", "revision"}:
        _fail()
    title, rev = metadata["title"], metadata["revision"]
    if (metadata["key"] != KEY or type(title) is not str or not 1 <= len(title) <= 120
            or not title.isprintable() or type(rev) is not int or not 1 <= rev <= 9999):
        _fail()
    _exact(result["content"], [{"type": "text", "text": _encoded(metadata).decode()}])
    check()
    # A literal read projection, never a model tool instruction or authority.
    return FixtureReceipt(KEY, title, rev, MANIFEST_SHA256)
