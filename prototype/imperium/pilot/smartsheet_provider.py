"""One exact owner-selected Smartsheet literal cell, transient only."""

from dataclasses import dataclass, field
from hashlib import sha256
from decimal import Decimal
import json
import math
import re
import time

import requests

from .contracts import Evidence, ProviderError
from .google import (
    _schema,
    _string,
    _validate,
    _unique_json_object,
    _reject_json_constant,
)


from . import google_tasks_provider as common

NAMESPACE = "smartsheet-read"
PROVIDER = "smartsheet"
SCOPES = frozenset({"READ_SHEETS"})
HOSTS = frozenset({"api.smartsheet.com", "api.smartsheet.eu", "api.smartsheet.au"})
CELL_GET = "smartsheet.cell.get"
SOURCE = "Smartsheet v2 exact current independently authorized owner-selected single literal cell; no formula or other cell."
RETENTION = "transient-only"
MAX_RESPONSE, MAX_SECONDS = 131072, 30.0
MAX_LEASE = 604799
_ACCOUNT, _TOKEN = common._ACCOUNT, common._TOKEN
_ID_PATTERN = r"[1-9][0-9]{0,18}"
_ID = re.compile(_ID_PATTERN + r"\Z", re.ASCII)
_SUBJECT = _ID
_CLIENT = re.compile(r"[A-Za-z0-9_-]{1,256}\Z", re.ASCII)
_ID_SCHEMA = _string(19, pattern="^" + _ID_PATTERN + "$")
CAPABILITIES = {
    CELL_GET: {
        "description": "Read one separately admitted owner sheet cell, ordinary TEXT_NUMBER or CHECKBOX only. No formulas, links, other cells or updates.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema(
            {field: _ID_SCHEMA for field in ("sheet_id", "row_id", "column_id")},
            ["sheet_id", "row_id", "column_id"],
        ),
    }
}


@dataclass(frozen=True)
class SmartsheetGrant:
    namespace: str
    account_id: str
    subject: str
    smartsheet_account_id: str
    client_id: str
    api_host: str
    sheet_id: str
    row_id: str
    column_id: str
    revision: int
    account_epoch: int
    scopes: frozenset[str]
    access_token: str = field(repr=False)
    expires_at: float = 0.0


def _matches(value, pattern):
    return type(value) is str and pattern.fullmatch(value) is not None


def identifier(value):
    if not _matches(value, _ID) or int(value) > 9223372036854775807:
        raise ProviderError("smartsheet-identifier-invalid")
    return value


def _same_id(value, expected):
    return type(value) is int and 0 < value <= 9223372036854775807 and str(value) == expected


def canonical_arguments(operation, args):
    if type(operation) is not str or operation != CELL_GET:
        raise ProviderError("unsupported-capability")
    _validate(args, CAPABILITIES[operation]["parameters"])
    return {field: identifier(args[field]) for field in ("sheet_id", "row_id", "column_id")}


def _external_id(args):
    return ":".join(args[field] for field in ("sheet_id", "row_id", "column_id"))


_utc, _timestamp, _literal, _proof = common._utc, common._timestamp, common._literal, common._check_proof


# Documented profile baseline includes private identity and account
# information; only exact ID and licensed-owner eligibility are inspected.
_PROFILE_KEYS = {
    "id",
    "account",
    "admin",
    "alternateEmails",
    "company",
    "customWelcomeScreenViewed",
    "department",
    "email",
    "firstName",
    "groupAdmin",
    "jiraAdmin",
    "lastLogin",
    "lastName",
    "licensedSheetCreator",
    "locale",
    "mobilePhone",
    "profileImage",
    "resourceViewer",
    "role",
    "salesforceAdmin",
    "salesforceUser",
    "timeZone",
    "title",
    "workPhone",
    "sheetCount",
}


def _identity(value, grant):
    if (
        type(value) is not dict
        or set(value) - _PROFILE_KEYS
        or not _same_id(value.get("id"), grant.subject)
        or value.get("licensedSheetCreator") is not True
        or type(value.get("account")) is not dict
        or set(value["account"]) - {"id", "name"}
        or not _same_id(value["account"].get("id"), grant.smartsheet_account_id)
    ):
        raise ProviderError("smartsheet-current-owner-unverified")


_SHEET_KEYS = {
    "id",
    "ownerId",
    "accessLevel",
    "name",
    "owner",
    "columns",
    "rows",
    "version",
    "createdAt",
    "modifiedAt",
    "permalink",
    "totalRowCount",
    "hasSummaryFields",
    "cellImageUploadEnabled",
    "dependenciesEnabled",
    "effectiveAttachmentOptions",
    "favorite",
    "ganttEnabled",
    "isMultiPicklistEnabled",
    "projectSettings",
    "readOnly",
    "resourceManagementEnabled",
    "resourceManagementType",
    "showParentRowsForFilters",
    "userPermissions",
    "userSettings",
}
_COLUMN_KEYS = {
    "id",
    "title",
    "type",
    "description",
    "hidden",
    "index",
    "locked",
    "lockedForUser",
    "width",
    "primary",
    "validation",
    "version",
    "symbol",
}
_ROW_KEYS = {
    "id",
    "cells",
    "rowNumber",
    "siblingId",
    "parentId",
    "createdAt",
    "modifiedAt",
    "expanded",
    "locked",
    "lockedForUser",
    "filteredOut",
    "inCriticalPath",
    "isChecked",
    "accessLevel",
}
_CELL_KEYS = {"columnId", "value", "displayValue"}


def _number_literal(value):
    if type(value) is int:
        text = str(value)
    elif (
        type(value) is Decimal
        and value.is_finite()
        and len(value.as_tuple().digits) <= 128
        and abs(value.as_tuple().exponent) <= 128
    ):
        text = format(value, "f")
    else:
        raise ProviderError("smartsheet-number-invalid")
    if not 1 <= len(text) <= 128 or not re.fullmatch(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?", text, re.ASCII):
        raise ProviderError("smartsheet-number-invalid")
    return text


def _cell(value, grant):
    if (
        type(value) is not dict
        or set(value) - _SHEET_KEYS
        or not _same_id(value.get("id"), grant.sheet_id)
        or not _same_id(value.get("ownerId"), grant.subject)
        or value.get("accessLevel") != "OWNER"
        or value.get("readOnly", False) is not False
        or value.get("hasSummaryFields", False) is not False
        or value.get("dependenciesEnabled", False) is not False
        or type(value.get("version")) is not int
        or not 0 <= value["version"] <= 9223372036854775807
        or type(value.get("columns")) is not list
        or len(value["columns"]) != 1
        or type(value.get("rows")) is not list
        or len(value["rows"]) != 1
    ):
        raise ProviderError("smartsheet-sheet-owner-or-selection-mismatch")
    column, row = value["columns"][0], value["rows"][0]
    if (
        type(column) is not dict
        or set(column) - _COLUMN_KEYS
        or not _same_id(column.get("id"), grant.column_id)
        or type(column.get("type")) is not str
        or column["type"] not in ("TEXT_NUMBER", "CHECKBOX")
        or column.get("hidden", False) is not False
        or "symbol" in column
        or (column.get("version", 0) != 0 or type(column.get("version", 0)) is not int)
        or type(row) is not dict
        or set(row) - _ROW_KEYS
        or not _same_id(row.get("id"), grant.row_id)
        or row.get("filteredOut", False) is not False
        or type(row.get("rowNumber")) is not int
        or not 1 <= row["rowNumber"] <= 9007199254740991
        or type(row.get("cells")) is not list
        or len(row["cells"]) != 1
    ):
        raise ProviderError("smartsheet-row-column-unverified")
    cell = row["cells"][0]
    # Unknown fields (including any formula/link/object/image) fail closed.
    if (
        type(cell) is not dict
        or set(cell) - _CELL_KEYS
        or not _same_id(cell.get("columnId"), grant.column_id)
    ):
        raise ProviderError("smartsheet-nonliteral-cell")
    if "value" not in cell:
        if cell.get("displayValue", "") != "":
            raise ProviderError("smartsheet-cell-value-uncertain")
        kind, literal = "empty", None
    elif column["type"] == "TEXT_NUMBER" and type(cell["value"]) is str:
        kind, literal = "text", _literal(cell["value"], 512, empty=True)
    elif column["type"] == "TEXT_NUMBER" and type(cell["value"]) in (int, Decimal):
        kind, literal = "number", _number_literal(cell["value"])
    elif column["type"] == "CHECKBOX" and type(cell["value"]) is bool:
        kind, literal = "boolean", cell["value"]
    else:
        raise ProviderError("smartsheet-nonliteral-cell")
    return {
        "sheet_title": _literal(value.get("name"), 512),
        "column_title": _literal(column.get("title"), 256),
        "row_number": row["rowNumber"],
        "cell_kind": kind,
        "value": literal,
        "sheet_version": str(value["version"]),
    }


class SmartsheetConnector:
    """One exact current owner-selected literal cell; no traversal."""

    def __init__(
        self,
        account_id,
        subject,
        smartsheet_account_id,
        client_id,
        api_host,
        sheet_id_value,
        row_id,
        column_id,
        revision,
        account_epoch,
        load_grant,
        *,
        transient_output=False,
        session=None,
        clock=time.time,
        monotonic=time.monotonic,
    ):
        # Existing generic durable Evidence paths must not accidentally use this
        # connector. Caller needs a verified transient-only host boundary.
        if transient_output is not True:
            raise ProviderError("smartsheet-transient-host-required")
        if (
            not _matches(account_id, _ACCOUNT)
            or not _matches(subject, _SUBJECT)
            or int(subject) > 9223372036854775807
            or not _matches(smartsheet_account_id, _SUBJECT)
            or int(smartsheet_account_id) > 9223372036854775807
            or not _matches(client_id, _CLIENT)
            or type(api_host) is not str
            or api_host not in HOSTS
            or not _matches(sheet_id_value, _ID)
            or not _matches(row_id, _ID)
            or not _matches(column_id, _ID)
            or any(int(v) > 9223372036854775807 for v in (sheet_id_value, row_id, column_id))
            or type(revision) is not int
            or revision <= 0
            or type(account_epoch) is not int
            or account_epoch < 0
            or not all(callable(value) for value in (load_grant, clock, monotonic))
        ):
            raise ProviderError("smartsheet-connection-invalid")
        self.account_id, self.subject, self.revision, self.account_epoch = (
            account_id,
            subject,
            revision,
            account_epoch,
        )
        self.smartsheet_account_id, self.client_id, self.api_host, self.sheet_id = (
            smartsheet_account_id,
            client_id,
            api_host,
            sheet_id_value,
        )
        self.row_id, self.column_id = row_id, column_id
        self.selection = {"sheet_id": self.sheet_id, "row_id": row_id, "column_id": column_id}
        self._load, self._clock, self._monotonic = load_grant, clock, monotonic
        self._session = requests.Session() if session is None else session
        self._owns_session, self._closed = session is None, False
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
            raise ProviderError("smartsheet-read-deadline")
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
            raise ProviderError("smartsheet-connection-unavailable") from None
        if (
            type(grant) is not SmartsheetGrant
            or grant.namespace != NAMESPACE
            or grant.account_id != self.account_id
            or grant.subject != self.subject
            or grant.smartsheet_account_id != self.smartsheet_account_id
            or grant.client_id != self.client_id
            or grant.api_host != self.api_host
            or grant.sheet_id != self.sheet_id
            or grant.row_id != self.row_id
            or grant.column_id != self.column_id
            or type(grant.revision) is not int
            or grant.revision != self.revision
            or type(grant.account_epoch) is not int
            or grant.account_epoch != self.account_epoch
            or (expected is not None and grant != expected)
        ):
            raise ProviderError("smartsheet-connection-changed")
        if type(grant.scopes) is not frozenset or grant.scopes != SCOPES:
            raise ProviderError("smartsheet-scope-missing-or-unapproved")
        if selected != self.selection:
            raise ProviderError("smartsheet-cell-not-admitted")
        if (
            type(grant.access_token) is not str
            or not 1 <= len(grant.access_token) <= 4096
            or not _TOKEN.fullmatch(grant.access_token)
        ):
            raise ProviderError("smartsheet-credential-invalid")
        now = self._clock()
        if (
            type(now) not in (int, float)
            or not math.isfinite(now)
            or type(grant.expires_at) not in (int, float)
            or not now < grant.expires_at <= min(253402300799, now + MAX_LEASE)
            or not math.isfinite(grant.expires_at)
        ):
            raise ProviderError("smartsheet-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        return grant, self._remaining(deadline)

    def _get(self, kind, selected, grant, authorized, deadline):
        _, remaining = self._checkpoint(selected, authorized, deadline, grant)
        api = "https://" + self.api_host + "/2.0"
        if kind == "identity":
            url, params = api + "/users/me", {}
        elif kind == "cell":
            args = canonical_arguments(CELL_GET, selected)
            url, params = (
                api + "/sheets/" + args["sheet_id"],
                {
                    "include": "ownerInfo",
                    "rowIds": args["row_id"],
                    "columnIds": args["column_id"],
                    "level": "2",
                },
            )
        else:
            raise ProviderError("smartsheet-unsupported-read")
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
            if type(response.status_code) is not int or response.status_code != 200:
                code = (
                    {
                        401: "smartsheet-reconnect-required",
                        403: "smartsheet-access-denied",
                        404: "smartsheet-cell-not-found",
                        429: "smartsheet-rate-limited",
                    }.get(response.status_code, "smartsheet-http-error")
                    if type(response.status_code) is int
                    else "smartsheet-http-error"
                )
                raise ProviderError(code)
            if response.headers.get("Retry-After") is not None:
                raise ProviderError("smartsheet-backoff")
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("smartsheet-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self._checkpoint(selected, authorized, deadline, grant)
                if type(chunk) is not bytes:
                    raise ProviderError("smartsheet-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("smartsheet-response-limit")
                chunks.append(chunk)
            raw = b"".join(chunks)
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
                parse_float=Decimal,
            )
            if type(value) is not dict or "error" in value:
                raise ProviderError("smartsheet-response-invalid")
        except requests.RequestException:
            raise ProviderError("smartsheet-network-error") from None
        except (ValueError, UnicodeError, RecursionError, TypeError, AttributeError, ArithmeticError):
            raise ProviderError("smartsheet-response-invalid") from None
        finally:
            if response is not None:
                try:
                    response.close()
                except Exception:
                    pass
        self._checkpoint(selected, authorized, deadline, grant)
        if kind == "identity":
            _identity(value, grant)
            projection = None
            verified = {"subject": grant.subject, "account": grant.smartsheet_account_id, "licensed": True}
        else:
            projection = _cell(value, grant)
            verified = {"selected": selected, "projection": projection}
        digest = sha256(json.dumps(verified, sort_keys=True, ensure_ascii=True).encode()).hexdigest()
        return projection, {"sha256": digest, "retrieved_at": _utc(self._clock())}

    def _identity(self, selected, grant, authorized, deadline):
        _, proof = self._get("identity", selected, grant, authorized, deadline)
        return proof

    def execute(self, operation, args, operation_id, authorized):
        selected = canonical_arguments(operation, args)
        deadline = self._monotonic() + MAX_SECONDS
        grant, _ = self._checkpoint(selected, authorized, deadline)
        identity_before = self._identity(selected, grant, authorized, deadline)
        metadata, cell_before = self._get("cell", selected, grant, authorized, deadline)
        second, cell_after = self._get("cell", selected, grant, authorized, deadline)
        if metadata != second:
            raise ProviderError("smartsheet-cell-changed")
        identity_after = self._identity(selected, grant, authorized, deadline)
        self._checkpoint(selected, authorized, deadline, grant)
        return Evidence(
            PROVIDER,
            operation,
            _external_id(selected),
            _utc(self._clock()),
            {
                "sheet_id": self.sheet_id,
                "row_id": self.row_id,
                "column_id": self.column_id,
                "cell": metadata,
                "account_id": self.account_id,
                "smartsheet_subject": self.subject,
                "smartsheet_account_id": self.smartsheet_account_id,
                "client_id": self.client_id,
                "api_host": self.api_host,
                "grant_namespace": NAMESPACE,
                "connection_revision": self.revision,
                "admission_epoch": self.account_epoch,
                "account_epoch": self.account_epoch,
                "identity_before": identity_before,
                "identity_after": identity_after,
                "cell_before": cell_before,
                "cell_after": cell_after,
                "metadata_retention": RETENTION,
                "source": SOURCE,
                "untrusted_content": True,
                "formula_evaluated": False,
                "recipient_authorized": False,
                "auto_import": False,
            },
        )


_FIELDS = {
    "sheet_id",
    "row_id",
    "column_id",
    "cell",
    "account_id",
    "smartsheet_subject",
    "smartsheet_account_id",
    "client_id",
    "api_host",
    "grant_namespace",
    "connection_revision",
    "admission_epoch",
    "account_epoch",
    "identity_before",
    "identity_after",
    "cell_before",
    "cell_after",
    "metadata_retention",
    "source",
    "untrusted_content",
    "formula_evaluated",
    "recipient_authorized",
    "auto_import",
}
_ERR = (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError)


def _receipt_counts(operation, args, data):
    args = canonical_arguments(operation, args)
    if (
        type(data) is not dict
        or not _FIELDS <= set(data)
        or set(data) - _FIELDS - {"task_epoch"}
        or any(data[field] != args[field] for field in ("sheet_id", "row_id", "column_id"))
        or not _matches(data["account_id"], _ACCOUNT)
        or not _matches(data["smartsheet_subject"], _SUBJECT)
        or not _matches(data["smartsheet_account_id"], _SUBJECT)
        or not _matches(data["client_id"], _CLIENT)
        or type(data["api_host"]) is not str
        or data["api_host"] not in HOSTS
        or data["grant_namespace"] != NAMESPACE
        or type(data["connection_revision"]) is not int
        or data["connection_revision"] <= 0
        or type(data["admission_epoch"]) is not int
        or data["admission_epoch"] < 0
        or type(data["account_epoch"]) is not int
        or data["account_epoch"] != data["admission_epoch"]
        or ("task_epoch" in data and (type(data["task_epoch"]) is not int or data["task_epoch"] < 0))
        or data["metadata_retention"] != RETENTION
        or data["source"] != SOURCE
        or data["untrusted_content"] is not True
        or any(data[k] is not False for k in ("formula_evaluated", "recipient_authorized", "auto_import"))
    ):
        raise ValueError()
    for key in ("identity_before", "identity_after", "cell_before", "cell_after"):
        _proof(data[key])
    value = data["cell"]
    if (
        type(value) is not dict
        or set(value) != {"sheet_title", "column_title", "row_number", "cell_kind", "value", "sheet_version"}
        or type(value["row_number"]) is not int
        or not 1 <= value["row_number"] <= 9007199254740991
        or type(value["sheet_version"]) is not str
        or not re.fullmatch(r"(?:0|[1-9][0-9]{0,18})", value["sheet_version"])
        or int(value["sheet_version"]) > 9223372036854775807
    ):
        raise ValueError()
    _literal(value["sheet_title"], 512)
    _literal(value["column_title"], 256)
    kind, literal = value["cell_kind"], value["value"]
    if kind == "empty" and literal is None:
        pass
    elif kind == "text":
        _literal(literal, 512, empty=True)
    elif (
        kind == "number"
        and type(literal) is str
        and 1 <= len(literal) <= 128
        and re.fullmatch(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?", literal, re.ASCII)
    ):
        pass
    elif kind == "boolean" and type(literal) is bool:
        pass
    else:
        raise ValueError()
    return 0, False


def _validated_evidence(operation, args, evidence):
    if type(evidence) is dict:
        if set(evidence) != {"provider", "operation", "external_id", "retrieved_at", "data", "verified"}:
            raise ValueError()
        evidence = Evidence(**evidence)
    if (
        type(evidence) is not Evidence
        or evidence.provider != PROVIDER
        or evidence.operation != operation
        or evidence.external_id != _external_id(canonical_arguments(operation, args))
        or evidence.verified is not True
    ):
        raise ValueError()
    _timestamp(evidence.retrieved_at)
    _receipt_counts(operation, args, evidence.data)
    return evidence


def transient_display(operation, args, evidence):
    try:
        checked = _validated_evidence(operation, args, evidence)
        return json.loads(
            json.dumps(
                {
                    "metadata_retention": RETENTION,
                    "cell": checked.data["cell"],
                    "formula_evaluated": False,
                },
                ensure_ascii=True,
            )
        )
    except _ERR:
        return None


def durable_audit_receipt(operation, args, evidence):
    try:
        checked = _validated_evidence(operation, args, evidence)
        return {
            "provider": PROVIDER,
            "operation": operation,
            "verified": True,
            "retrieved_at": checked.retrieved_at,
            "provider_metadata_persisted": False,
        }
    except _ERR:
        return None


def render_smartsheet_receipt(operation, args, evidence, *, profile="friend"):
    try:
        _validated_evidence(operation, args, evidence)
        return "I checked your selected Smartsheet cell. It is the saved literal value; I did not evaluate formulas."
    except _ERR:
        return None
