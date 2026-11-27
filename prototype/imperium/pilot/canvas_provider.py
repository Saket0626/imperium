"""Portable, read-only Canvas operations, bound to an admitted account grant.

An existing protected connection manager must supply the grant and its current
revision. This module neither acquires nor stores tokens, enables accounts,
refreshes grants, nor writes to Canvas. Provider content is evidence, not
instructions or authority. No result survives a changed grant at return.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import http.client
import json
import math
import re
import time
from typing import Callable
from urllib.parse import parse_qsl, urlencode, urlsplit

from ..canvas_assignment import (
    _Invalid,
    _bounded_values,
    _constant,
    _field,
    _float,
    _identity,
    _integer,
    _pairs,
    _preflight,
    _string,
)
from ..canvas_read import CAP, CanvasReadFault, _TOKEN, _origin, _verified_tls_context
from .contracts import Evidence, ProviderError


COURSES_SCOPE = "url:GET|/api/v1/courses"
ASSIGNMENTS_SCOPE = "url:GET|/api/v1/courses/:course_id/assignments"
COURSES = "canvas.courses.list"
ASSIGNMENTS = "canvas.assignments.list"
PAGE_SIZE = 10
MAX_PAGES = 4
MAX_SECONDS = 45.0  # Course enrollment proof and assignment pages may both be needed.
_ACCOUNT = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")
_PAGE = re.compile(r"[A-Za-z0-9_-]{1,96}\Z")


def _schema(properties, required=()):
    return {
        "type": "object",
        "properties": properties,
        "required": list(required),
        "additionalProperties": False,
    }


CAPABILITIES = {
    COURSES: {
        "description": "List a bounded set of Canvas courses for the connected student; check result coverage.",
        "mutation": False,
        "scopes": [COURSES_SCOPE],
        "parameters": _schema({}),
    },
    ASSIGNMENTS: {
        "description": "List assignment names and reported due dates for an exact confirmed Canvas course ID; no submissions or grades.",
        "mutation": False,
        "scopes": [COURSES_SCOPE, ASSIGNMENTS_SCOPE],
        "parameters": _schema(
            {"course_id": {"type": "string", "minLength": 1, "maxLength": 19}}, ["course_id"]
        ),
    },
}


@dataclass(frozen=True)
class CanvasGrant:
    """Trusted Canvas snapshot; epoch is this provider's admission fence."""

    account_id: str
    origin: str
    canvas_user_id: str
    revision: int
    scopes: frozenset[str]
    access_token: str = field(repr=False)
    expires_at: float | None = None
    epoch: int | None = None


def _safe_origin(value):
    try:
        return _origin(value)
    except CanvasReadFault:
        raise ProviderError("canvas-institution-invalid") from None


def _canonical_id(value):
    try:
        return _identity(value)[0]
    except _Invalid:
        raise ProviderError("canvas-identity-invalid") from None


def _title(value):
    text = _string(value, 256)
    if any(ord(char) < 32 or 127 <= ord(char) < 160 for char in text):
        raise _Invalid("canvas-control-character")
    return text


def _load_page(content):
    """Same pure bounded JSON decoder as desktop, without desktop broker imports."""
    try:
        text = content.decode("utf-8")
        _preflight(text)
        value = json.loads(
            text, object_pairs_hook=_pairs, parse_int=_integer, parse_float=_float, parse_constant=_constant
        )
    except (UnicodeError, ValueError, RecursionError):
        raise _Invalid("json") from None
    _bounded_values(value)
    if type(value) is not list or len(value) > PAGE_SIZE:
        raise _Invalid("page-bound")
    return value


def _utc(timestamp):
    return datetime.fromtimestamp(timestamp, timezone.utc).isoformat().replace("+00:00", "Z")


def _get(origin, path, token, timeout):
    """No proxies, cookies, redirects, writes, ambient SSL key log, or retries."""
    connection = http.client.HTTPSConnection(
        urlsplit(origin).hostname, port=443, timeout=timeout, context=_verified_tls_context()
    )
    try:
        connection.request(
            "GET",
            path,
            headers={
                "Authorization": "Bearer " + token,
                "Accept": "application/json",
                "Accept-Encoding": "identity",
            },
        )
        response = connection.getresponse()
        return (
            response.status,
            response.getheader("Content-Type"),
            response.getheader("Content-Encoding"),
            response.read(CAP + 1) if response.status == 200 else b"",
            response.getheader("Link"),
        )
    finally:
        connection.close()


def _next_page(origin, resource, fixed, current, header):
    """Follow only an unambiguous next link for this exact admitted collection.

    Canvas pagination cursors are opaque; a deliberately narrow cursor profile
    follows common numeric/bookmark cursors without treating the URL as authority.
    Malformed or unsupported links fail closed rather than claim completeness.
    """
    if header is None:
        return None
    if (
        type(header) is not str
        or not 1 <= len(header) <= 4096
        or not header.isascii()
        or any(ord(char) < 32 or ord(char) == 127 for char in header)
    ):
        raise ProviderError("canvas-pagination-invalid")
    links = [
        re.fullmatch(r' *<([^<> ]+)> *; *rel="(current|next|prev|first|last)" *', part)
        for part in header.split(",")
    ]
    if any(link is None for link in links):
        raise ProviderError("canvas-pagination-invalid")
    next_links = [link[1] for link in links if link is not None and link[2] == "next"]
    if not next_links:
        return None
    if len(next_links) != 1:
        raise ProviderError("canvas-pagination-invalid")
    try:
        target = urlsplit(next_links[0])
        pairs = parse_qsl(
            target.query,
            strict_parsing=True,
            keep_blank_values=True,
            errors="strict",
            max_num_fields=len(fixed) + 1,
        )
        params = dict(pairs)
        page = params.pop("page", None)
        if (
            f"{target.scheme}://{target.netloc}" != origin
            or target.path != resource
            or target.fragment
            or len(pairs) != len(params) + 1
            or params != fixed
            or not isinstance(page, str)
            or not _PAGE.fullmatch(page)
            or page in ("1", current)
        ):
            raise ValueError()
        return page
    except (UnicodeError, ValueError):
        raise ProviderError("canvas-pagination-invalid") from None


class CanvasConnector:
    """Exact owner/institution/principal adapter; no cache or credential retention.

    ``load_grant(account_id)`` must consult the authoritative protected connection
    manager afresh, return None on disconnect, and advance its revision on any
    replacement. The callback and expected institution/identity are trusted
    host configuration, never model arguments. An in-flight read cannot undo
    already-dispatched HTTP; revoked results are discarded before publication.
    """

    def __init__(
        self,
        account_id,
        origin,
        canvas_user_id,
        load_grant: Callable[[str], CanvasGrant | None],
        *,
        _transport=None,
        clock=time.time,
        monotonic=time.monotonic,
    ):
        if not isinstance(account_id, str) or not _ACCOUNT.fullmatch(account_id) or not callable(load_grant):
            raise ProviderError("canvas-account-invalid")
        self.account_id = account_id
        self.origin = _safe_origin(origin)
        self.canvas_user_id = _canonical_id(canvas_user_id)
        self._load_grant = load_grant
        self._transport = _get if _transport is None else _transport
        self._clock, self._monotonic = clock, monotonic
        self._closed = False

    def close(self):
        self._closed = True

    def _checkpoint(self, authorized, scopes, deadline, expected=None):
        try:
            allowed = not self._closed and authorized() is True
        except Exception:
            allowed = False
        if not allowed:
            raise ProviderError("permission-revoked")
        remaining = deadline - self._monotonic()
        if remaining <= 0:
            raise ProviderError("canvas-read-deadline")
        try:
            grant = self._load_grant(self.account_id)
        except Exception:
            raise ProviderError("canvas-connection-unavailable") from None
        if grant is None:
            raise ProviderError("canvas-disconnected")
        if (
            type(grant) is not CanvasGrant
            or grant.account_id != self.account_id
            or grant.origin != self.origin
            or grant.canvas_user_id != self.canvas_user_id
            or type(grant.revision) is not int
            or grant.revision < 1
        ):
            raise ProviderError("canvas-connection-mismatch")
        if expected is not None and grant != expected:
            raise ProviderError("canvas-connection-changed")
        if type(grant.scopes) is not frozenset or not set(scopes).issubset(grant.scopes):
            raise ProviderError("canvas-scope-missing")
        if (
            type(grant.access_token) is not str
            or not 1 <= len(grant.access_token) <= 4096
            or not _TOKEN.fullmatch(grant.access_token)
        ):
            raise ProviderError("canvas-credential-invalid")
        if grant.expires_at is not None and (
            type(grant.expires_at) not in (int, float)
            or not math.isfinite(grant.expires_at)
            or grant.expires_at <= self._clock()
        ):
            raise ProviderError("canvas-reconnect-required")
        # A connection loader may block while consent changes.
        try:
            allowed = not self._closed and authorized() is True
        except Exception:
            allowed = False
        if not allowed:
            raise ProviderError("permission-revoked")
        remaining = deadline - self._monotonic()
        if remaining <= 0:
            raise ProviderError("canvas-read-deadline")
        return grant, remaining

    def _page(self, path, grant, scopes, authorized, deadline):
        _, remaining = self._checkpoint(authorized, scopes, deadline, grant)
        try:
            response = self._transport(self.origin, path, grant.access_token, min(5.0, remaining))
        except Exception:
            raise ProviderError("canvas-read-unavailable", retryable=True) from None
        self._checkpoint(authorized, scopes, deadline, grant)
        if type(response) is not tuple or len(response) != 5:
            raise ProviderError("canvas-response-invalid")
        status, content_type, encoding, body, header = response
        if type(status) is not int or status != 200:
            code = (
                "canvas-reconnect-required"
                if status == 401
                else "canvas-access-denied"
                if status == 403
                else "canvas-read-unavailable"
            )
            raise ProviderError(
                code, retryable=type(status) is int and (status == 429 or 500 <= status <= 599)
            )
        if (
            type(content_type) is not str
            or len(content_type) > 256
            or content_type.split(";")[0].strip().lower() != "application/json"
            or encoding not in (None, "identity")
            or type(body) is not bytes
            or not 1 <= len(body) <= CAP
        ):
            raise ProviderError("canvas-response-invalid")
        return body, header

    def _collection(self, resource, fixed, grant, scopes, authorized, deadline, project):
        items, pages, cursors, identities = [], [], set(), set()
        cursor = None
        for _ in range(MAX_PAGES):
            query = dict(fixed)
            if cursor is not None:
                query["page"] = cursor
            body, header = self._page(resource + "?" + urlencode(query), grant, scopes, authorized, deadline)
            try:
                rows = _load_page(body)
                for row in rows:
                    if type(row) is not dict:
                        raise _Invalid("invalid-row")
                    item = project(row)
                    if item["id"] in identities:
                        raise _Invalid("duplicate-id")
                    identities.add(item["id"])
                    items.append(item)
            except _Invalid:
                raise ProviderError("canvas-response-invalid") from None
            pages.append(
                {
                    "retrieved_at": _utc(self._clock()),
                    "sha256": hashlib.sha256(body).hexdigest(),
                    "count": len(rows),
                }
            )
            cursor = _next_page(self.origin, resource, fixed, cursor, header)
            if cursor is None:
                break
            if cursor in cursors:
                raise ProviderError("canvas-pagination-invalid")
            cursors.add(cursor)
        return {"items": items, "pages": pages, "coverage_complete": cursor is None, "count": len(items)}

    @staticmethod
    def _course(row):
        item = {"id": _identity(row.get("id"))[0], "name": _title(row.get("name"))}
        # Missing/null labels are not invented.
        if row.get("course_code") is not None:
            item["course_code"] = _title(row["course_code"])
        return item

    @staticmethod
    def _assignment(row, course_id):
        if _identity(row.get("course_id"))[0] != course_id:
            raise _Invalid("course-mismatch")
        item = {"id": _identity(row.get("id"))[0], "course_id": course_id, "title": _title(row.get("name"))}
        # The existing timestamp decoder distinguishes missing, null and
        # reported offsets. No grade, submission, HTML, or student identity.
        due = _field(row, "due_at")
        item["due_state"] = due["state"]
        if due["state"] == "value":
            item["due_at"] = due["value"]
            item["due_offset_semantics"] = due["offset_semantics"]
        return item

    def execute(self, operation, args, operation_id, authorized: Callable[[], bool]):
        if operation not in CAPABILITIES:
            raise ProviderError("unsupported-capability")
        if type(args) is not dict or set(args) != ({"course_id"} if operation == ASSIGNMENTS else set()):
            raise ProviderError("invalid-arguments")
        course_id = None
        if operation == ASSIGNMENTS:
            if type(args["course_id"]) is not str:
                raise ProviderError("invalid-arguments")
            course_id = _canonical_id(args["course_id"])
        scopes = CAPABILITIES[operation]["scopes"]
        deadline = self._monotonic() + MAX_SECONDS
        grant, _ = self._checkpoint(authorized, scopes, deadline)
        courses = self._collection(
            "/api/v1/courses",
            {"enrollment_type": "student", "per_page": str(PAGE_SIZE)},
            grant,
            scopes,
            authorized,
            deadline,
            self._course,
        )
        if course_id is None:
            data = {**courses, "collection": "student courses"}
        else:
            # Do not take a model-supplied ID as proof of current enrollment.
            matched = next((item for item in courses["items"] if item["id"] == course_id), None)
            if matched is None:
                raise ProviderError("canvas-course-not-confirmed")
            assignments = self._collection(
                f"/api/v1/courses/{course_id}/assignments",
                {"per_page": str(PAGE_SIZE)},
                grant,
                scopes,
                authorized,
                deadline,
                lambda row: self._assignment(row, course_id),
            )
            data = {
                **assignments,
                "collection": "course assignments",
                "course": matched,
                "course_enrollment_pages": courses["pages"],
                "course_enrollment_coverage_complete": courses["coverage_complete"],
                "date_authority": "Canvas-reported due dates, not independently verified deadlines or submission status",
            }
        self._checkpoint(authorized, scopes, deadline, grant)
        return Evidence(
            "canvas",
            operation,
            course_id,
            _utc(self._clock()),
            {
                **data,
                "institution": self.origin,
                "canvas_user_id": self.canvas_user_id,
                "account_id": self.account_id,
                "grant_namespace": "canvas",
                "connection_revision": grant.revision,
                "admission_epoch": grant.epoch,
                "account_epoch": grant.epoch,
                "source": "authenticated Canvas GET; collection coverage only",
            },
        )
