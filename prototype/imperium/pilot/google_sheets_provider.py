"""Isolated Google Sheets read contract, not enabled by Workspace grants.

Only a separate host-attested grant over exact spreadsheet IDs may authorize
these fixed GETs. User-entered cell values are inert data; formulas are never
evaluated or followed, and no effective/calculated values or writes are fetched.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
import re
import time
import unicodedata
from urllib.parse import quote

import requests

from .contracts import Evidence, ProviderError
from .google import (
    IDENTITY_EMAIL,
    USERINFO_URL,
    _schema,
    _string,
    _validate,
    _unique_json_object,
    _reject_json_constant,
)


NAMESPACE = "google-sheets-read"
PROVIDER = "google-sheets"
IDENTITY_SCOPE = "openid"
SHEETS_READ_SCOPE = "https://www.googleapis.com/auth/spreadsheets.readonly"
SCOPES = frozenset({IDENTITY_SCOPE, IDENTITY_EMAIL, SHEETS_READ_SCOPE})
API = "https://sheets.googleapis.com/v4/spreadsheets"
METADATA = "sheets.metadata.get"
RANGE_READ = "sheets.range.read"
SOURCE = "authenticated Google Sheets GET; independently admitted spreadsheet read grant"
MAX_ADMITTED_FILES = 20
MAX_TABS = 24
MAX_PROVIDER_TABS = 256
MAX_ROWS = 40
MAX_COLUMNS = 12
MAX_CELLS = 200
MAX_CELL_TEXT = 1000
MAX_TOTAL_TEXT = 12000
MAX_RESPONSE = 262144
MAX_SECONDS = 45.0
_ACCOUNT = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")
_SUBJECT = re.compile(r"[A-Za-z0-9_-]{1,255}\Z")
_ID = re.compile(r"[A-Za-z0-9_-]{1,256}\Z")
_TOKEN = re.compile(r"[A-Za-z0-9._~+/-]+=*\Z")
_HASH = re.compile(r"[a-f0-9]{64}\Z")
_A1 = re.compile(r"([A-Za-z]{1,3})([1-9][0-9]{0,7})(?::([A-Za-z]{1,3})([1-9][0-9]{0,7}))?\Z")
_SHEET_TYPES = {"GRID", "OBJECT", "DATA_SOURCE"}
_SHEET_FIELDS = "sheetId,title,sheetType,gridProperties(rowCount,columnCount),hidden"
METADATA_FIELDS = "spreadsheetId,properties(title,locale,timeZone),sheets(properties(" + _SHEET_FIELDS + "))"
GRID_FIELDS = (
    "spreadsheetId,sheets(properties("
    + _SHEET_FIELDS
    + "),data(startRow,startColumn,rowData(values(userEnteredValue)))"
)

CAPABILITIES = {
    METADATA: {
        "description": "Read bounded tab metadata of one exact admitted Google Sheets spreadsheet; no cell contents.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema(
            {"spreadsheet_id": _string(256, pattern=r"^[A-Za-z0-9_-]+$")}, ["spreadsheet_id"]
        ),
    },
    RANGE_READ: {
        "description": "Read user-entered values of one exact admitted spreadsheet, literal sheet title and finite A1 rectangle; formulas remain text, not calculated results.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema(
            {
                "spreadsheet_id": _string(256, pattern=r"^[A-Za-z0-9_-]+$"),
                "sheet_title": _string(100),
                "range": _string(
                    30, pattern=r"^[A-Za-z]{1,3}[1-9][0-9]{0,7}(?::[A-Za-z]{1,3}[1-9][0-9]{0,7})?$"
                ),
            },
            ["spreadsheet_id", "sheet_title", "range"],
        ),
    },
}


@dataclass(frozen=True)
class SheetsGrant:
    namespace: str
    account_id: str
    subject: str
    revision: int
    account_epoch: int  # separate admission epoch, never a Workspace/Gmail grant
    scopes: frozenset[str]
    spreadsheet_ids: tuple[str, ...]
    access_token: str = field(repr=False)
    expires_at: float


@dataclass(frozen=True)
class Rectangle:
    a1: str
    row: int  # zero-based
    column: int
    rows: int
    columns: int

    @property
    def cells(self):
        return self.rows * self.columns


def spreadsheet_id(value, *, argument=False):
    if type(value) is not str or not _ID.fullmatch(value):
        raise ProviderError("invalid-arguments" if argument else "sheets-response-invalid")
    return value


def _text(value, limit, *, empty=False, body=False, argument=False):
    code = "invalid-arguments" if argument else "sheets-response-invalid"
    if type(value) is not str or len(value) > limit or (not empty and not value.strip()):
        raise ProviderError(code)
    try:
        value.encode("utf-8")
    except UnicodeError:
        raise ProviderError(code) from None
    if any(
        unicodedata.category(char).startswith("C")
        and char not in "\u200c\u200d"
        and not (body and char in "\n\r\t")
        for char in value
    ):
        raise ProviderError(code)
    return value


def sheet_title(value, *, argument=False):
    return _text(value, 100, argument=argument)


def _column(value):
    result = 0
    for char in value.upper():
        result = result * 26 + ord(char) - 64
    return result


def _letters(number):
    result = ""
    while number:
        number, digit = divmod(number - 1, 26)
        result = chr(65 + digit) + result
    return result


def rectangle(value):
    if type(value) is not str or (match := _A1.fullmatch(value)) is None:
        raise ProviderError("invalid-arguments")
    left, top, right, bottom = match.groups()
    row, col = int(top), _column(left)
    last_row, last_col = int(bottom or top), _column(right or left)
    rows, cols = last_row - row + 1, last_col - col + 1
    if not (
        1 <= row <= last_row <= 10_000_000
        and 1 <= col <= last_col <= 18278
        and 1 <= rows <= MAX_ROWS
        and 1 <= cols <= MAX_COLUMNS
        and rows * cols <= MAX_CELLS
    ):
        raise ProviderError("sheets-range-limit")
    first = f"{_letters(col)}{row}"
    last = f"{_letters(last_col)}{last_row}"
    return Rectangle(first if first == last else f"{first}:{last}", row - 1, col - 1, rows, cols)


def canonical_arguments(operation, args):
    if type(operation) is not str or operation not in CAPABILITIES:
        raise ProviderError("unsupported-capability")
    _validate(args, CAPABILITIES[operation]["parameters"])
    selected = {"spreadsheet_id": spreadsheet_id(args["spreadsheet_id"], argument=True)}
    if operation == RANGE_READ:
        selected |= {
            "sheet_title": sheet_title(args["sheet_title"], argument=True),
            "range": rectangle(args["range"]).a1,
        }
    return selected


def admitted_ids(value):
    if type(value) is not tuple or not 1 <= len(value) <= MAX_ADMITTED_FILES:
        raise ProviderError("sheets-admission-invalid")
    validated = tuple(spreadsheet_id(x, argument=True) for x in value)
    if len(set(validated)) != len(validated):
        raise ProviderError("sheets-admission-invalid")
    return validated


def _utc(now):
    try:
        return datetime.fromtimestamp(now, timezone.utc).isoformat()
    except (ValueError, OverflowError, TypeError, OSError):
        raise ProviderError("sheets-clock-unavailable") from None


def _timestamp(value):
    value = _text(value, 80)
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError
    except (ValueError, OverflowError):
        raise ProviderError("sheets-response-invalid") from None
    return value


def _bounded_integer(value, minimum, maximum):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ProviderError("sheets-response-invalid")
    return value


def _tab(value):
    if type(value) is not dict:
        raise ProviderError("sheets-response-invalid")
    selected = value.get("properties")
    if type(selected) is not dict:
        raise ProviderError("sheets-response-invalid")
    sheet_id = _bounded_integer(selected.get("sheetId"), 0, 2**31 - 1)
    title = sheet_title(selected.get("title"))
    kind = selected.get("sheetType", "GRID")
    if type(kind) is not str or kind not in _SHEET_TYPES:
        raise ProviderError("sheets-response-invalid")
    hidden = selected.get("hidden", False)
    if type(hidden) is not bool:
        raise ProviderError("sheets-response-invalid")
    item = {"sheet_id": sheet_id, "title": title, "sheet_type": kind, "hidden": hidden}
    grid = selected.get("gridProperties")
    if kind == "GRID" or grid is not None:
        if type(grid) is not dict:
            raise ProviderError("sheets-response-invalid")
        item |= {
            "rows": _bounded_integer(grid.get("rowCount"), 1, 10_000_000),
            "columns": _bounded_integer(grid.get("columnCount"), 1, 18278),
        }
    return item


def _metadata(value, expected):
    if spreadsheet_id(value.get("spreadsheetId")) != expected:
        raise ProviderError("sheets-result-mismatch")
    properties = value.get("properties")
    sheets = value.get("sheets")
    if type(properties) is not dict or type(sheets) is not list or not 1 <= len(sheets) <= MAX_PROVIDER_TABS:
        raise ProviderError("sheets-response-invalid")
    metadata = {"spreadsheet_id": expected, "title": _text(properties.get("title"), 512)}
    for key, target in (("locale", "locale"), ("timeZone", "time_zone")):
        if key in properties:
            metadata[target] = _text(properties[key], 80)
    tabs = [_tab(row) for row in sheets]
    if len({tab["sheet_id"] for tab in tabs}) != len(tabs) or len({tab["title"] for tab in tabs}) != len(
        tabs
    ):
        raise ProviderError("sheets-result-mismatch")
    # Metadata operation must not include grid bytes, even if a provider ignores a mask.
    if any(row.get("data") for row in sheets):
        raise ProviderError("sheets-result-mismatch")
    return metadata, tabs


def _selected_tab(tabs, title, selected):
    found = [tab for tab in tabs if tab["title"] == title]
    if len(found) != 1:
        raise ProviderError("sheets-tab-not-found")
    tab = found[0]
    if tab["sheet_type"] != "GRID":
        raise ProviderError("sheets-non-grid-tab")
    if selected.row + selected.rows > tab["rows"] or selected.column + selected.columns > tab["columns"]:
        raise ProviderError("sheets-range-outside-tab")
    return tab


def _cell(value, remaining):
    if type(value) is not dict or set(value) - {"userEnteredValue"}:
        raise ProviderError("sheets-response-invalid")
    raw = value.get("userEnteredValue")
    if raw is None and "userEnteredValue" not in value:
        return None
    if type(raw) is not dict:
        raise ProviderError("sheets-response-invalid")
    if not raw:
        return None  # ExtendedValue with no union member has no entered value.
    if len(raw) != 1:
        raise ProviderError("sheets-response-invalid")
    key, scalar = next(iter(raw.items()))
    if key in {"stringValue", "formulaValue"}:
        literal = _text(scalar, MAX_RESPONSE, empty=key == "stringValue", body=True)
        if key == "formulaValue" and not literal.startswith("="):
            raise ProviderError("sheets-response-invalid")
        kept = literal[: min(MAX_CELL_TEXT, remaining)]
        return {
            "kind": "formula" if key == "formulaValue" else "text",
            "value": kept,
            "observed_characters": len(literal),
            "truncated": len(kept) < len(literal),
        }
    if key == "numberValue" and type(scalar) in (int, float):
        try:
            valid = math.isfinite(scalar)
        except OverflowError:
            valid = False
        if valid:
            return {"kind": "number", "value": scalar}
    if key == "boolValue" and type(scalar) is bool:
        return {"kind": "boolean", "value": scalar}
    raise ProviderError("sheets-response-invalid")


def _grid(value, expected, tab, selected):
    if spreadsheet_id(value.get("spreadsheetId")) != expected:
        raise ProviderError("sheets-result-mismatch")
    sheets = value.get("sheets")
    if type(sheets) is not list or len(sheets) != 1 or _tab(sheets[0]) != tab:
        raise ProviderError("sheets-result-mismatch")
    blocks = sheets[0].get("data", [])
    if type(blocks) is not list or len(blocks) > 1:
        raise ProviderError("sheets-result-mismatch")
    cells = []
    observed = retained = truncated = 0
    if blocks:
        block = blocks[0]
        if type(block) is not dict or set(block) - {"startRow", "startColumn", "rowData"}:
            raise ProviderError("sheets-response-invalid")
        start_row = _bounded_integer(block.get("startRow", 0), 0, 10_000_000)
        start_col = _bounded_integer(block.get("startColumn", 0), 0, 18278)
        if (start_row, start_col) != (selected.row, selected.column):
            raise ProviderError("sheets-result-mismatch")
        rows = block.get("rowData", [])
        if type(rows) is not list or len(rows) > selected.rows:
            raise ProviderError("sheets-result-mismatch")
        for row_offset, row in enumerate(rows):
            if type(row) is not dict or set(row) - {"values"}:
                raise ProviderError("sheets-response-invalid")
            values = row.get("values", [])
            if type(values) is not list or len(values) > selected.columns:
                raise ProviderError("sheets-result-mismatch")
            for col_offset, cell in enumerate(values):
                item = _cell(cell, MAX_TOTAL_TEXT - retained)
                if item is None:
                    continue
                if item["kind"] in {"text", "formula"}:
                    observed += item["observed_characters"]
                    retained += len(item["value"])
                    truncated += int(item["truncated"])
                address = f"{_letters(selected.column + col_offset + 1)}{selected.row + row_offset + 1}"
                cells.append({"cell": address} | item)
    return {
        "sheet_id": tab["sheet_id"],
        "sheet_title": tab["title"],
        "range": selected.a1,
        "grid_block_returned": bool(blocks),
        "requested_cells": selected.cells,
        "entered_cells": len(cells),
        "cells_without_returned_entered_value": selected.cells - len(cells),
        "formula_cells": sum(cell["kind"] == "formula" for cell in cells),
        "observed_text_characters": observed,
        "returned_text_characters": retained,
        "truncated_cells": truncated,
        "cells": cells,
        "projection": "user-entered-values-only; calculated, formatted and generated values omitted",
    }


class GoogleSheetsConnector:
    """Exact admitted spreadsheet, fixed TLS destinations, bounded GET only."""

    def __init__(
        self,
        account_id,
        subject,
        revision,
        account_epoch,
        load_grant,
        *,
        session=None,
        clock=time.time,
        monotonic=time.monotonic,
    ):
        if (
            type(account_id) is not str
            or not _ACCOUNT.fullmatch(account_id)
            or type(subject) is not str
            or not _SUBJECT.fullmatch(subject)
            or type(revision) is not int
            or revision <= 0
            or type(account_epoch) is not int
            or account_epoch < 0
            or not callable(load_grant)
            or not callable(clock)
            or not callable(monotonic)
        ):
            raise ProviderError("sheets-connection-invalid")
        self.account_id, self.subject, self.revision, self.account_epoch = (
            account_id,
            subject,
            revision,
            account_epoch,
        )
        self._load, self._clock, self._monotonic = load_grant, clock, monotonic
        self._session = requests.Session() if session is None else session
        self._owns_session = session is None
        self._closed = False
        if isinstance(self._session, requests.Session):
            self._session.trust_env = False
            self._session.auth = None
            self._session.verify = True
            self._session.cert = None
            self._session.proxies.clear()

    def close(self):
        self._closed = True
        if self._owns_session:
            self._session.close()

    def _remaining(self, deadline):
        remaining = deadline - self._monotonic()
        if not math.isfinite(remaining) or remaining <= 0:
            raise ProviderError("sheets-read-deadline")
        return remaining

    def _checkpoint(self, selected, authorized, deadline, expected=None):
        def allowed():
            try:
                return not self._closed and authorized() is True
            except Exception:
                return False

        self._remaining(deadline)
        if not allowed():
            raise ProviderError("permission-revoked")
        try:
            grant = self._load(self.account_id)
        except Exception:
            raise ProviderError("sheets-connection-unavailable") from None
        if (
            type(grant) is not SheetsGrant
            or grant.namespace != NAMESPACE
            or grant.account_id != self.account_id
            or grant.subject != self.subject
            or type(grant.revision) is not int
            or grant.revision != self.revision
            or type(grant.account_epoch) is not int
            or grant.account_epoch != self.account_epoch
            or (expected is not None and grant != expected)
        ):
            raise ProviderError("sheets-connection-changed")
        if type(grant.scopes) is not frozenset or grant.scopes != SCOPES:
            raise ProviderError("sheets-scope-missing-or-unapproved")
        if selected not in admitted_ids(grant.spreadsheet_ids):
            raise ProviderError("sheets-spreadsheet-not-admitted")
        if (
            type(grant.access_token) is not str
            or not 1 <= len(grant.access_token) <= 4096
            or not _TOKEN.fullmatch(grant.access_token)
        ):
            raise ProviderError("sheets-credential-invalid")
        now = self._clock()
        if (
            type(grant.expires_at) not in (float, int)
            or not math.isfinite(grant.expires_at)
            or type(now) not in (float, int)
            or not math.isfinite(now)
            or grant.expires_at <= now
        ):
            raise ProviderError("sheets-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        return grant, self._remaining(deadline)

    def _get(self, url, params, selected, grant, authorized, deadline):
        _, remaining = self._checkpoint(selected, authorized, deadline, grant)
        response = None
        try:
            if isinstance(self._session, requests.Session):
                self._session.cookies.clear()
            response = self._session.request(
                "GET",
                url,
                params=params,
                headers={
                    "Authorization": "Bearer " + grant.access_token,
                    "Accept": "application/json",
                    "Accept-Encoding": "identity",
                },
                timeout=(min(5.0, remaining), min(15.0, remaining)),
                allow_redirects=False,
                stream=True,
            )
            status = response.status_code
            if type(status) is not int or status != 200:
                code = {
                    401: "sheets-reconnect-required",
                    403: "sheets-access-denied",
                    404: "sheets-not-found",
                    429: "sheets-rate-limited",
                }.get(status, "sheets-http-error")
                raise ProviderError(
                    code, retryable=type(status) is int and (status == 429 or 500 <= status <= 599)
                )
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("sheets-response-invalid")
            chunks = []
            size = 0
            for chunk in response.iter_content(16384):
                self._checkpoint(selected, authorized, deadline, grant)
                if type(chunk) is not bytes:
                    raise ProviderError("sheets-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("sheets-response-limit")
                chunks.append(chunk)
            raw = b"".join(chunks)
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict:
                raise ProviderError("sheets-response-invalid")
        except requests.RequestException:
            raise ProviderError("sheets-network-error", retryable=True) from None
        except (ValueError, UnicodeError, RecursionError, TypeError, AttributeError):
            raise ProviderError("sheets-response-invalid") from None
        finally:
            if response is not None:
                try:
                    response.close()
                except Exception:
                    raise ProviderError("sheets-network-error", retryable=True) from None
        self._checkpoint(selected, authorized, deadline, grant)
        return value, {"sha256": sha256(raw).hexdigest(), "retrieved_at": _utc(self._clock())}

    def _identity(self, selected, grant, authorized, deadline):
        value, _ = self._get(USERINFO_URL, {}, selected, grant, authorized, deadline)
        if type(value.get("sub")) is not str or value["sub"] != grant.subject:
            raise ProviderError("sheets-identity-mismatch")

    def execute(self, operation, args, operation_id, authorized):
        args = canonical_arguments(operation, args)
        selected = args["spreadsheet_id"]
        deadline = self._monotonic() + MAX_SECONDS
        grant, _ = self._checkpoint(selected, authorized, deadline)
        self._identity(selected, grant, authorized, deadline)
        url = API + "/" + quote(selected, safe="")
        value, meta_proof = self._get(
            url,
            {"fields": METADATA_FIELDS, "includeGridData": "false"},
            selected,
            grant,
            authorized,
            deadline,
        )
        metadata, tabs = _metadata(value, selected)
        proofs = {"metadata": meta_proof}
        if operation == METADATA:
            result = metadata | {
                "sheets": tabs[:MAX_TABS],
                "total_sheets": len(tabs),
                "omitted_sheets": max(0, len(tabs) - MAX_TABS),
                "content_retrieved": False,
            }
        else:
            selected_range = rectangle(args["range"])
            title = args["sheet_title"]
            tab = _selected_tab(tabs, title, selected_range)
            # Always quote a literal tab title so a named range, default tab,
            # or caller-provided A1 expression cannot change the selected sheet.
            a1 = "'" + title.replace("'", "''") + "'!" + selected_range.a1
            value, grid_proof = self._get(
                url, {"fields": GRID_FIELDS, "ranges": a1}, selected, grant, authorized, deadline
            )
            result = {"spreadsheet_id": selected} | _grid(value, selected, tab, selected_range)
            proofs["grid"] = grid_proof
        self._identity(selected, grant, authorized, deadline)
        self._checkpoint(selected, authorized, deadline, grant)
        return Evidence(
            PROVIDER,
            operation,
            selected,
            _utc(self._clock()),
            result
            | {
                "account_id": self.account_id,
                "google_subject": self.subject,
                "connection_revision": self.revision,
                "admission_epoch": self.account_epoch,
                "account_epoch": self.account_epoch,
                "grant_namespace": NAMESPACE,
                "untrusted_content": True,
                "source": SOURCE,
                "responses": proofs,
            },
        )


def render_sheets_receipt(evidence, *, profile="friend"):
    """Return only deterministic factual counts; never expose cell text to the model."""
    if type(evidence) is dict:
        try:
            evidence = Evidence(**evidence)
        except TypeError:
            raise ProviderError("sheets-receipt-invalid") from None
    if (
        type(evidence) is not Evidence
        or evidence.verified is not True
        or evidence.provider != PROVIDER
        or type(evidence.operation) is not str
        or evidence.operation not in CAPABILITIES
        or type(evidence.data) is not dict
    ):
        raise ProviderError("sheets-receipt-invalid")
    data = evidence.data
    _timestamp(evidence.retrieved_at)
    if (
        spreadsheet_id(data.get("spreadsheet_id")) != evidence.external_id
        or data.get("grant_namespace") != NAMESPACE
        or data.get("source") != SOURCE
        or data.get("untrusted_content") is not True
    ):
        raise ProviderError("sheets-receipt-invalid")
    if (
        type(data.get("account_id")) is not str
        or not _ACCOUNT.fullmatch(data["account_id"])
        or type(data.get("google_subject")) is not str
        or not _SUBJECT.fullmatch(data["google_subject"])
    ):
        raise ProviderError("sheets-receipt-invalid")
    _bounded_integer(data.get("connection_revision"), 1, 2**63 - 1)
    epoch = _bounded_integer(data.get("admission_epoch"), 0, 2**63 - 1)
    if type(data.get("account_epoch")) is not int or data["account_epoch"] != epoch:
        raise ProviderError("sheets-receipt-invalid")
    proofs = data.get("responses")
    expected = {"metadata"} if evidence.operation == METADATA else {"metadata", "grid"}
    if type(proofs) is not dict or set(proofs) != expected:
        raise ProviderError("sheets-receipt-invalid")
    for proof in proofs.values():
        if (
            type(proof) is not dict
            or set(proof) != {"sha256", "retrieved_at"}
            or type(proof["sha256"]) is not str
            or not _HASH.fullmatch(proof["sha256"])
        ):
            raise ProviderError("sheets-receipt-invalid")
        _timestamp(proof["retrieved_at"])
    if evidence.operation == METADATA:
        tabs = data.get("sheets")
        total = _bounded_integer(data.get("total_sheets"), 1, MAX_PROVIDER_TABS)
        omitted = _bounded_integer(data.get("omitted_sheets"), 0, MAX_PROVIDER_TABS)
        if (
            type(tabs) is not list
            or len(tabs) != min(total, MAX_TABS)
            or total - len(tabs) != omitted
            or data.get("content_retrieved") is not False
        ):
            raise ProviderError("sheets-receipt-invalid")
        _text(data.get("title"), 512)
        for key in ("locale", "time_zone"):
            if key in data:
                _text(data[key], 80)
        ids, titles = set(), set()
        for tab in tabs:
            if type(tab) is not dict:
                raise ProviderError("sheets-receipt-invalid")
            sheet_id = _bounded_integer(tab.get("sheet_id"), 0, 2**31 - 1)
            title = sheet_title(tab.get("title"))
            kind = tab.get("sheet_type")
            if (
                type(kind) is not str
                or kind not in _SHEET_TYPES
                or type(tab.get("hidden")) is not bool
                or sheet_id in ids
                or title in titles
            ):
                raise ProviderError("sheets-receipt-invalid")
            ids.add(sheet_id)
            titles.add(title)
            if kind == "GRID" or "rows" in tab or "columns" in tab:
                _bounded_integer(tab.get("rows"), 1, 10_000_000)
                _bounded_integer(tab.get("columns"), 1, 18278)
        if profile == "robotic":
            return f"Spreadsheet metadata: {total} tabs; {len(tabs)} shown in Activity. No cell values retrieved."
        if profile == "butler":
            return f"I've checked the selected spreadsheet's metadata. It has {total} tabs, with {len(tabs)} shown in Activity. I have not retrieved any cell values."
        return f"I read the selected spreadsheet's metadata. It has {total} tabs; {len(tabs)} are shown in Activity. I didn't retrieve any cell values."
    _bounded_integer(data.get("sheet_id"), 0, 2**31 - 1)
    sheet_title(data.get("sheet_title"))
    selected = rectangle(data.get("range"))
    cells = data.get("cells")
    if (
        selected.a1 != data["range"]
        or type(cells) is not list
        or len(cells) > selected.cells
        or type(data.get("grid_block_returned")) is not bool
        or (cells and not data["grid_block_returned"])
        or data.get("projection")
        != "user-entered-values-only; calculated, formatted and generated values omitted"
    ):
        raise ProviderError("sheets-receipt-invalid")
    last = (-1, -1)
    observed = returned = truncated = formulas = 0
    for cell in cells:
        if type(cell) is not dict:
            raise ProviderError("sheets-receipt-invalid")
        p = rectangle(cell.get("cell"))
        point = (p.row, p.column)
        if (
            p.cells != 1
            or p.a1 != cell["cell"]
            or point <= last
            or not (
                selected.row <= p.row < selected.row + selected.rows
                and selected.column <= p.column < selected.column + selected.columns
            )
        ):
            raise ProviderError("sheets-receipt-invalid")
        last = point
        kind = cell.get("kind")
        value = cell.get("value")
        if kind in ("text", "formula"):
            if set(cell) != {"cell", "kind", "value", "observed_characters", "truncated"}:
                raise ProviderError("sheets-receipt-invalid")
            literal = _text(value, MAX_CELL_TEXT, empty=True, body=True)
            count = _bounded_integer(cell.get("observed_characters"), len(literal), MAX_RESPONSE)
            if (
                len(literal) != min(count, MAX_CELL_TEXT, MAX_TOTAL_TEXT - returned)
                or type(cell.get("truncated")) is not bool
                or cell["truncated"] != (count > len(literal))
                or (kind == "formula" and (count == 0 or (literal and not literal.startswith("="))))
            ):
                raise ProviderError("sheets-receipt-invalid")
            returned += len(literal)
            observed += count
            truncated += int(cell["truncated"])
            formulas += int(kind == "formula")
        elif kind in ("number", "boolean"):
            if set(cell) != {"cell", "kind", "value"}:
                raise ProviderError("sheets-receipt-invalid")
            try:
                valid = (
                    type(value) is bool
                    if kind == "boolean"
                    else type(value) in (int, float) and math.isfinite(value)
                )
            except OverflowError:
                valid = False
            if not valid:
                raise ProviderError("sheets-receipt-invalid")
        else:
            raise ProviderError("sheets-receipt-invalid")
    counts = {
        "requested_cells": selected.cells,
        "entered_cells": len(cells),
        "cells_without_returned_entered_value": selected.cells - len(cells),
        "formula_cells": formulas,
        "observed_text_characters": observed,
        "returned_text_characters": returned,
        "truncated_cells": truncated,
    }
    if any(type(data.get(key)) is not int or data[key] != value for key, value in counts.items()):
        raise ProviderError("sheets-receipt-invalid")
    opening = {
        "robotic": f"Entered values in {selected.a1}:",
        "butler": f"I've checked the user-entered values in {selected.a1}.",
    }.get(profile, f"I read user-entered values in {selected.a1}.")
    text = f"{opening} {len(cells)} of the {selected.cells} requested cells returned entered values."
    if formulas:
        text += f" {formulas} formula cells are represented as text."
    if truncated:
        text += f" {truncated} cells were shortened to fit the read limit."
    return text + " I didn't retrieve calculated values. Open Activity for the exact returned cells."
