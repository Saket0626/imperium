"""Independent Airtable OAuth, one exact selected-field scalar record page."""

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime
from hashlib import sha256
import json
import math
import re
import threading
import time

import requests

from .contracts import Evidence, ProviderError
from .google import _schema, _string, _validate, _unique_json_object, _reject_json_constant
from .google_forms_provider import _utc as _peer_utc, _timestamp as _peer_timestamp, _proof


PROVIDER = "airtable"
NAMESPACE = "airtable-read"
RECORDS_LIST = "airtable.records.list"
SCOPES = frozenset({"data.records:read"})
SOURCE = "authenticated Airtable v0 exact independently admitted base, table and scalar fields; one page"
RETENTION = "transient-only"
API = "https://api.airtable.com/v0"
MAX_TARGETS = 20
MAX_FIELDS = 4
MAX_RESULTS = 10
DEFAULT_RESULTS = 5
MAX_RESPONSE = 262144
MAX_SECONDS = 30.0
MAX_TEXT_BYTES = 4096
PREVIEW_BYTES = 192
MAX_TOKEN = 4096
_ACCOUNT = re.compile(r"[A-Za-z0-9_-]{1,128}\Z", re.ASCII)
_TOKEN = re.compile(r"[A-Za-z0-9._~+/-]{8,4096}={0,2}\Z", re.ASCII)
_SUFFIX = r"[A-Za-z0-9]{14}"
_PATTERNS = {
    prefix: re.compile(prefix + _SUFFIX + r"\Z", re.ASCII) for prefix in ("usr", "app", "tbl", "fld", "rec")
}
_NUM = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[Ee][+-]?[0-9]{1,3})?\Z", re.ASCII)
_ERR = (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError, InvalidOperation)
CAPABILITIES = {
    RECORDS_LIST: {
        "description": "Read one bounded first page of exact selected scalar fields in one independently admitted Airtable base/table. No attachments, linked records, comments, formulas/search, inventory, continuation or writes. Explicitly reviewed host read only.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema(
            {
                "base_id": _string(17, pattern="^app" + _SUFFIX + "$"),
                "table_id": _string(17, pattern="^tbl" + _SUFFIX + "$"),
                "field_ids": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": MAX_FIELDS,
                    "items": _string(17, pattern="^fld" + _SUFFIX + "$"),
                },
                "max_results": {"type": "integer", "minimum": 1, "maximum": MAX_RESULTS},
            },
            ["base_id", "table_id", "field_ids"],
        ),
    }
}


def resource_id(value, prefix, *, argument=False):
    if type(value) is not str or not _PATTERNS[prefix].fullmatch(value):
        raise ProviderError("invalid-arguments" if argument else "airtable-identity-invalid")
    return value


def canonical_arguments(operation, args):
    if operation != RECORDS_LIST:
        raise ProviderError("unsupported-capability")
    _validate(args, CAPABILITIES[operation]["parameters"])
    fields = [resource_id(value, "fld", argument=True) for value in args["field_ids"]]
    count = args.get("max_results", DEFAULT_RESULTS)
    if len(set(fields)) != len(fields) or type(count) is not int or not 1 <= count <= MAX_RESULTS:
        raise ProviderError("invalid-arguments")
    return {
        "base_id": resource_id(args["base_id"], "app", argument=True),
        "table_id": resource_id(args["table_id"], "tbl", argument=True),
        "field_ids": fields,
        "max_results": count,
    }


@dataclass(frozen=True)
class TableBinding:
    base_id: str
    table_id: str
    field_ids: tuple[str, ...]


def admitted_targets(rows):
    if type(rows) is not tuple or not 1 <= len(rows) <= MAX_TARGETS:
        raise ProviderError("airtable-admission-invalid")
    result = {}
    for row in rows:
        if type(row) is not TableBinding or type(row.field_ids) is not tuple:
            raise ProviderError("airtable-admission-invalid")
        args = canonical_arguments(
            RECORDS_LIST, {"base_id": row.base_id, "table_id": row.table_id, "field_ids": list(row.field_ids)}
        )
        key = (args["base_id"], args["table_id"])
        if key in result:
            raise ProviderError("airtable-admission-invalid")
        result[key] = frozenset(args["field_ids"])
    return result


@dataclass(frozen=True)
class AirtableGrant:
    namespace: str
    account_id: str
    subject: str
    revision: int
    account_epoch: int
    scopes: frozenset[str]
    targets: tuple[TableBinding, ...]
    access_token: str = field(repr=False)
    expires_at: float = 0.0


def _admitted(grant, selected):
    fields = admitted_targets(grant.targets).get((selected["base_id"], selected["table_id"]))
    return fields is not None and set(selected["field_ids"]) <= fields


def _identity(value, subject):
    # whoami returns scopes for OAuth, not PAT. No email scope, no profile.
    if (
        type(value) is not dict
        or set(value) != {"id", "scopes"}
        or value["id"] != subject
        or value["scopes"] != sorted(SCOPES)
    ):
        raise ProviderError("airtable-identity-or-scope-mismatch")


def _number_literal(value):
    if type(value) is not str or len(value) > 96 or not _NUM.fullmatch(value):
        raise ProviderError("airtable-response-invalid")
    try:
        decimal = Decimal(value)
        exponent = decimal.as_tuple().exponent
        if (
            not decimal.is_finite()
            or type(exponent) is not int
            or abs(exponent) > 308
            or abs(decimal.adjusted()) > 308
        ):
            raise ValueError()
    except (InvalidOperation, ValueError, TypeError):
        raise ProviderError("airtable-response-invalid") from None
    return value


def _utc(value):
    try:
        return _peer_utc(value)
    except ProviderError:
        raise ProviderError("airtable-clock-unavailable") from None


def _timestamp(value):
    try:
        return _peer_timestamp(value)
    except ProviderError:
        raise ProviderError("airtable-response-invalid") from None


def _parse_decimal(value):
    return Decimal(_number_literal(value))


def _text_bytes(value, maximum):
    if type(value) is not str or any(ord(c) < 32 and c not in "\n\t" or 127 <= ord(c) <= 159 for c in value):
        raise ProviderError("airtable-response-invalid")
    try:
        raw = value.encode("utf-8")
    except UnicodeError:
        raise ProviderError("airtable-response-invalid") from None
    if len(raw) > maximum:
        raise ProviderError("airtable-cell-limit")
    return raw


def _cell(value):
    if value is None:
        return {"kind": "null", "value": None}
    if type(value) is bool:
        return {"kind": "boolean", "value": value}
    if type(value) in (int, Decimal):
        return {"kind": "number", "value": _number_literal(str(value))}
    if type(value) is str:
        raw = _text_bytes(value, MAX_TEXT_BYTES)
        # exact contiguous prefix; never silently truncate UTF8 or pretend it
        # represents the whole field. At most 3 trailing byte positions omitted.
        preview = raw[:PREVIEW_BYTES].decode("utf-8", errors="ignore")
        return {
            "kind": "text",
            "value": preview,
            "bytes_reported": len(raw),
            "truncated": len(raw) > PREVIEW_BYTES,
        }
    # Attachment, linked-record, collaborator/multiselect, complex or other
    # non-scalar cell. Do not display or follow nested identifiers/URLs.
    raise ProviderError("airtable-nonscalar-cell-unapproved")


def _page(value, selected):
    if type(value) is not dict or not {"records"} <= set(value) or set(value) - {"records", "offset"}:
        raise ProviderError("airtable-response-invalid")
    records = value["records"]
    if type(records) is not list or len(records) > selected["max_results"]:
        raise ProviderError("airtable-response-invalid")
    partial = "offset" in value
    if partial and (
        type(value["offset"]) is not str
        or not value["offset"]
        or len(value["offset"]) > 1024
        or any(ord(c) < 32 or ord(c) > 126 for c in value["offset"])
    ):
        raise ProviderError("airtable-response-invalid")
    seen = set()
    rows = []
    for record in records:
        if type(record) is not dict or set(record) != {"id", "createdTime", "fields"}:
            raise ProviderError("airtable-response-invalid")
        identifier = resource_id(record["id"], "rec")
        if identifier in seen:
            raise ProviderError("airtable-response-invalid")
        seen.add(identifier)
        _timestamp(record["createdTime"])
        fields = record["fields"]
        if type(fields) is not dict or set(fields) - set(selected["field_ids"]):
            raise ProviderError("airtable-fields-mismatch")
        rows.append(
            [
                _cell(fields[name]) if name in fields else {"kind": "not-returned", "value": None}
                for name in selected["field_ids"]
            ]
        )
    # Offset and record IDs are not retained even in the projected evidence.
    return {"rows": rows, "more_available": partial, "coverage": "bounded-first-page-unspecified-order"}


class AirtableRateGate:
    """Conservative process-wide one page operation per second, no queue/retry."""

    def __init__(self, *, monotonic=time.monotonic, wall_clock=time.time):
        self._mono, self._clock = monotonic, wall_clock
        self._lock = threading.Lock()
        self._inflight, self._next = False, 0.0

    def reserve(self):
        with self._lock:
            now = self._mono()
            if self._inflight or not math.isfinite(now) or now < self._next:
                raise ProviderError("airtable-local-rate-limited")
            self._inflight, self._next = True, now + 1.0

    def release(self):
        with self._lock:
            self._inflight = False

    def throttled(self, retry_after):
        delay = 30.0
        try:
            if type(retry_after) is str and re.fullmatch(r"[0-9]{1,8}", retry_after):
                delay = max(delay, float(retry_after))
            elif type(retry_after) is str and retry_after.isascii() and retry_after.isdecimal():
                delay = math.inf  # cannot shorten a huge provider delay
            elif type(retry_after) is str and len(retry_after) <= 128:
                date = parsedate_to_datetime(retry_after)
                if date.utcoffset() is not None:
                    delay = max(delay, date.timestamp() - self._clock())
        except (ValueError, TypeError, AttributeError, OverflowError, OSError):
            pass
        with self._lock:
            now = self._mono()
            if math.isfinite(now):
                self._next = max(self._next, now + delay)


PROCESS_RATE_GATE = AirtableRateGate()


class AirtableConnector:
    def __init__(
        self,
        account_id,
        subject,
        revision,
        account_epoch,
        load_grant,
        *,
        transient_output=False,
        session=None,
        clock=time.time,
        monotonic=time.monotonic,
        rate_gate=None,
    ):
        if transient_output is not True:
            raise ProviderError("airtable-transient-host-required")
        if (
            type(account_id) is not str
            or not _ACCOUNT.fullmatch(account_id)
            or resource_id(subject, "usr") != subject
            or type(revision) is not int
            or revision <= 0
            or type(account_epoch) is not int
            or account_epoch < 0
            or not all(callable(value) for value in (load_grant, clock, monotonic))
        ):
            raise ProviderError("airtable-connection-invalid")
        self.account_id, self.subject, self.revision, self.account_epoch = (
            account_id,
            subject,
            revision,
            account_epoch,
        )
        self._load, self._clock, self._mono = load_grant, clock, monotonic
        self._gate = PROCESS_RATE_GATE if rate_gate is None else rate_gate
        if type(self._gate) is not AirtableRateGate:
            raise ProviderError("airtable-connection-invalid")
        self._session = requests.Session() if session is None else session
        self._owns_session, self._closed = session is None, False
        if isinstance(self._session, requests.Session):
            self._session.trust_env = False
            self._session.auth = None
            self._session.cert = None
            self._session.verify = True
            self._session.proxies.clear()

    def close(self):
        self._closed = True
        if self._owns_session:
            self._session.close()

    def _checkpoint(self, selected, authorized, deadline, expected=None):
        def allowed():
            try:
                return not self._closed and authorized() is True
            except Exception:
                return False

        remaining = deadline - self._mono()
        if not math.isfinite(remaining) or not 0 < remaining <= MAX_SECONDS:
            raise ProviderError("airtable-read-deadline")
        if not allowed():
            raise ProviderError("permission-revoked")
        try:
            grant = self._load(self.account_id)
        except Exception:
            raise ProviderError("airtable-connection-unavailable") from None
        if (
            type(grant) is not AirtableGrant
            or grant.namespace != NAMESPACE
            or grant.account_id != self.account_id
            or grant.subject != self.subject
            or type(grant.revision) is not int
            or grant.revision != self.revision
            or type(grant.account_epoch) is not int
            or grant.account_epoch != self.account_epoch
            or expected is not None
            and grant != expected
        ):
            raise ProviderError("airtable-connection-changed")
        if type(grant.scopes) is not frozenset or grant.scopes != SCOPES:
            raise ProviderError("airtable-scope-missing-or-unapproved")
        if not _admitted(grant, selected):
            raise ProviderError("airtable-target-not-admitted")
        if (
            type(grant.access_token) is not str
            or len(grant.access_token) > MAX_TOKEN
            or not _TOKEN.fullmatch(grant.access_token)
        ):
            raise ProviderError("airtable-credential-invalid")
        now = self._clock()
        if (
            type(now) not in (int, float)
            or not math.isfinite(now)
            or not 0 <= now <= 253402300799
            or type(grant.expires_at) not in (int, float)
            or not math.isfinite(grant.expires_at)
            or not now < grant.expires_at <= min(253402300799, now + 3600)
        ):
            raise ProviderError("airtable-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        remaining = deadline - self._mono()
        if not math.isfinite(remaining) or not 0 < remaining <= MAX_SECONDS:
            raise ProviderError("airtable-read-deadline")
        return grant, remaining

    def _get(self, kind, selected, grant, authorized, deadline):
        _, remaining = self._checkpoint(selected, authorized, deadline, grant)
        if kind == "identity":
            url, params = API + "/meta/whoami", {}
        elif kind == "page":
            url = (
                API
                + "/"
                + resource_id(selected["base_id"], "app")
                + "/"
                + resource_id(selected["table_id"], "tbl")
            )
            params = {
                "fields[]": selected["field_ids"],
                "returnFieldsByFieldId": "true",
                "pageSize": str(selected["max_results"]),
            }
        else:
            raise ProviderError("airtable-unsupported-read")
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
                timeout=(min(5.0, remaining), min(10.0, remaining)),
                allow_redirects=False,
                stream=True,
            )
            if response.status_code == 429:
                self._gate.throttled(response.headers.get("Retry-After"))
            if type(response.status_code) is not int or response.status_code != 200:
                raise ProviderError(
                    {
                        401: "airtable-reconnect-required",
                        403: "airtable-access-denied",
                        404: "airtable-target-unavailable",
                        429: "airtable-rate-limited",
                    }.get(response.status_code, "airtable-http-error")
                )
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("airtable-response-invalid")
            length = response.headers.get("Content-Length")
            if length is not None and (not re.fullmatch(r"[0-9]{1,9}", length) or int(length) > MAX_RESPONSE):
                raise ProviderError("airtable-response-limit")
            raw = bytearray()
            for chunk in response.iter_content(16384):
                self._checkpoint(selected, authorized, deadline, grant)
                if type(chunk) is not bytes or len(raw) + len(chunk) > MAX_RESPONSE:
                    raise ProviderError("airtable-response-limit")
                raw.extend(chunk)
            if length is not None and len(raw) != int(length):
                raise ProviderError("airtable-response-invalid")
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_float=_parse_decimal,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict or "error" in value:
                raise ProviderError("airtable-response-invalid")
        except requests.RequestException:
            raise ProviderError("airtable-network-error") from None
        except (
            ValueError,
            UnicodeError,
            RecursionError,
            TypeError,
            AttributeError,
            OverflowError,
            InvalidOperation,
        ):
            raise ProviderError("airtable-response-invalid") from None
        finally:
            if response is not None:
                try:
                    response.close()
                except Exception:
                    pass
        self._checkpoint(selected, authorized, deadline, grant)
        return value, {"sha256": sha256(raw).hexdigest(), "retrieved_at": _utc(self._clock())}

    def execute(self, operation, args, operation_id, authorized):
        selected = canonical_arguments(operation, args)
        deadline = self._mono() + MAX_SECONDS
        grant, _ = self._checkpoint(selected, authorized, deadline)
        self._gate.reserve()
        try:
            return self._execute_bound(operation, selected, grant, authorized, deadline)
        finally:
            self._gate.release()

    def _execute_bound(self, operation, selected, grant, authorized, deadline):
        raw, before = self._get("identity", selected, grant, authorized, deadline)
        _identity(raw, grant.subject)
        raw, page_read = self._get("page", selected, grant, authorized, deadline)
        page = _page(raw, selected)
        del raw
        raw, after = self._get("identity", selected, grant, authorized, deadline)
        _identity(raw, grant.subject)
        self._checkpoint(selected, authorized, deadline, grant)
        result = Evidence(
            PROVIDER,
            RECORDS_LIST,
            selected["table_id"],
            _utc(self._clock()),
            {
                **selected,
                "page": page,
                "account_id": self.account_id,
                "airtable_subject": self.subject,
                "grant_namespace": NAMESPACE,
                "connection_revision": self.revision,
                "admission_epoch": self.account_epoch,
                "account_epoch": self.account_epoch,
                "source": SOURCE,
                "metadata_retention": RETENTION,
                "untrusted_content": True,
                "identity_before": before,
                "identity_after": after,
                "page_response": page_read,
                "ownership_verified": False,
                "recipient_authorized": False,
                "auto_import": False,
            },
        )
        _receipt_counts(operation, selected, result.data)
        return result


def _check_cell(value):
    if type(value) is not dict or value.get("kind") not in {
        "text",
        "not-returned",
        "null",
        "boolean",
        "number",
    }:
        raise ValueError()
    kind = value["kind"]
    if kind == "text":
        if set(value) != {"kind", "value", "bytes_reported", "truncated"}:
            raise ValueError()
        length = len(_text_bytes(value["value"], PREVIEW_BYTES))
        reported, truncated = value["bytes_reported"], value["truncated"]
        if (
            type(reported) is not int
            or not 0 <= reported <= MAX_TEXT_BYTES
            or type(truncated) is not bool
            or truncated != (reported > PREVIEW_BYTES)
            or not truncated
            and length != reported
            or truncated
            and not PREVIEW_BYTES - 3 <= length <= PREVIEW_BYTES
        ):
            raise ValueError()
    elif set(value) != {"kind", "value"}:
        raise ValueError()
    elif kind in {"not-returned", "null"} and value["value"] is not None:
        raise ValueError()
    elif kind == "boolean" and type(value["value"]) is not bool:
        raise ValueError()
    elif kind == "number":
        _number_literal(value["value"])


def _receipt_counts(operation, args, data):
    selected = canonical_arguments(operation, args)
    required = set(selected) | {
        "page",
        "account_id",
        "airtable_subject",
        "grant_namespace",
        "connection_revision",
        "admission_epoch",
        "account_epoch",
        "source",
        "metadata_retention",
        "untrusted_content",
        "identity_before",
        "identity_after",
        "page_response",
        "ownership_verified",
        "recipient_authorized",
        "auto_import",
    }
    if (
        type(data) is not dict
        or not required <= set(data)
        or set(data) - required - {"task_epoch"}
        or "task_epoch" in data
        and (type(data["task_epoch"]) is not int or data["task_epoch"] < 0)
        or canonical_arguments(operation, {k: data[k] for k in selected}) != selected
        or type(data["account_id"]) is not str
        or not _ACCOUNT.fullmatch(data["account_id"])
        or resource_id(data["airtable_subject"], "usr") != data["airtable_subject"]
        or data["grant_namespace"] != NAMESPACE
        or type(data["connection_revision"]) is not int
        or data["connection_revision"] <= 0
        or type(data["admission_epoch"]) is not int
        or data["admission_epoch"] < 0
        or type(data["account_epoch"]) is not int
        or data["account_epoch"] != data["admission_epoch"]
        or data["source"] != SOURCE
        or data["metadata_retention"] != RETENTION
        or data["untrusted_content"] is not True
        or any(
            data[key] is not False for key in ("ownership_verified", "recipient_authorized", "auto_import")
        )
    ):
        raise ValueError()
    for key in ("identity_before", "page_response", "identity_after"):
        _proof(data[key])
    page = data["page"]
    if (
        type(page) is not dict
        or set(page) != {"rows", "more_available", "coverage"}
        or type(page["more_available"]) is not bool
        or page["coverage"] != "bounded-first-page-unspecified-order"
        or type(page["rows"]) is not list
        or len(page["rows"]) > selected["max_results"]
    ):
        raise ValueError()
    for row in page["rows"]:
        if type(row) is not list or len(row) != len(selected["field_ids"]):
            raise ValueError()
        for cell in row:
            _check_cell(cell)
    return len(page["rows"]), page["more_available"]


def _validated_evidence(operation, args, evidence):
    if type(evidence) is dict:
        evidence = Evidence(**evidence)
    if (
        type(evidence) is not Evidence
        or evidence.provider != PROVIDER
        or evidence.operation != operation
        or evidence.external_id != canonical_arguments(operation, args)["table_id"]
        or evidence.verified is not True
    ):
        raise ValueError()
    _timestamp(evidence.retrieved_at)
    _receipt_counts(operation, args, evidence.data)
    return evidence


def transient_display(operation, args, evidence):
    try:
        checked = _validated_evidence(operation, args, evidence)
        display = {
            "metadata_retention": RETENTION,
            "page": checked.data["page"],
            "column_count": len(checked.data["field_ids"]),
            "ownership_verified": False,
            "recipient_authorized": False,
            "auto_import": False,
        }
        return json.loads(json.dumps(display, ensure_ascii=True))
    except _ERR:
        return None


def durable_audit_receipt(operation, args, evidence):
    try:
        checked = _validated_evidence(operation, args, evidence)
        return {
            "provider": PROVIDER,
            "operation": RECORDS_LIST,
            "verified": True,
            "retrieved_at": checked.retrieved_at,
            "provider_metadata_persisted": False,
        }
    except _ERR:
        return None


def render_airtable_receipt(operation, args, evidence, *, profile="friend"):
    if durable_audit_receipt(operation, args, evidence) is not None:
        return "I checked the reviewed Airtable table's selected fields. The temporary first-page result is not an entire-table read."
    return None
