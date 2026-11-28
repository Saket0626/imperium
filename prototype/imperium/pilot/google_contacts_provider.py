"""Exact owner-admitted Google Contacts record read, separate from Gmail/Calendar.

Contact records are user-entered/provider data, never recipient verification,
identity selection, standing permission, auto-import or send authority.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
import re
import time
import unicodedata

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


NAMESPACE = "google-contacts-read"
PROVIDER = "google-contacts"
CONTACT_GET = "people.contact.get"
IDENTITY_SCOPE = "openid"
CONTACTS_READ_SCOPE = "https://www.googleapis.com/auth/contacts.readonly"
SCOPES = frozenset({IDENTITY_SCOPE, IDENTITY_EMAIL, CONTACTS_READ_SCOPE})
API = "https://people.googleapis.com/v1/"
FIELDS = "metadata,names,emailAddresses,phoneNumbers"
SOURCE_TYPE = "READ_SOURCE_TYPE_CONTACT"
SOURCE = "authenticated Google People GET; exact independently admitted contact record"
MAX_ADMITTED = 20
MAX_VALUES = 20
MAX_RESPONSE = 131072
MAX_SECONDS = 45.0
_ACCOUNT = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")
_SUBJECT = re.compile(r"[A-Za-z0-9_-]{1,255}\Z")
_RESOURCE = re.compile(r"people/c[A-Za-z0-9_-]{1,255}\Z", re.ASCII)
_SOURCE_ID = re.compile(r"[A-Za-z0-9_-]{1,256}\Z", re.ASCII)
_TOKEN = re.compile(r"[A-Za-z0-9._~+/-]+=*\Z", re.ASCII)
_HASH = re.compile(r"[a-f0-9]{64}\Z")
_E164 = re.compile(r"\+[1-9][0-9]{1,14}\Z", re.ASCII)

CAPABILITIES = {
    CONTACT_GET: {
        "description": "Read names and literal email/phone fields of one exact previously admitted Google Contacts resource; no recipient selection or import.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema(
            {"resource_name": _string(263, pattern=r"^people/c[A-Za-z0-9_-]{1,255}$")}, ["resource_name"]
        ),
    }
}


def _matches(value, pattern):
    return type(value) is str and pattern.fullmatch(value) is not None


def resource_name(value, *, argument=False):
    if not _matches(value, _RESOURCE):
        raise ProviderError("invalid-arguments" if argument else "contacts-response-invalid")
    return value


@dataclass(frozen=True)
class ContactBinding:
    resource_name: str
    source_id: str


def admitted_contacts(rows):
    if (
        type(rows) is not tuple
        or not 1 <= len(rows) <= MAX_ADMITTED
        or any(
            type(row) is not ContactBinding
            or not _matches(row.resource_name, _RESOURCE)
            or not _matches(row.source_id, _SOURCE_ID)
            for row in rows
        )
        or len({row.resource_name for row in rows}) != len(rows)
        or len({row.source_id for row in rows}) != len(rows)
    ):
        raise ProviderError("contacts-admission-invalid")
    return {row.resource_name: row.source_id for row in rows}


@dataclass(frozen=True)
class ContactsGrant:
    namespace: str
    account_id: str
    subject: str
    revision: int
    account_epoch: int
    scopes: frozenset[str]
    contacts: tuple[ContactBinding, ...]
    access_token: str = field(repr=False)
    expires_at: float


def canonical_arguments(operation, args):
    if operation != CONTACT_GET:
        raise ProviderError("unsupported-capability")
    _validate(args, CAPABILITIES[operation]["parameters"])
    return {"resource_name": resource_name(args["resource_name"], argument=True)}


def _utc(now):
    try:
        return datetime.fromtimestamp(now, timezone.utc).isoformat().replace("+00:00", "Z")
    except (ValueError, TypeError, OverflowError, OSError):
        raise ProviderError("contacts-response-invalid") from None


def _text(value, limit):
    if type(value) is not str or not value.strip() or len(value) > limit:
        raise ProviderError("contacts-response-invalid")
    try:
        value.encode("utf-8")
    except UnicodeError:
        raise ProviderError("contacts-response-invalid") from None
    if any(unicodedata.category(char).startswith("C") and char not in "\u200c\u200d" for char in value):
        raise ProviderError("contacts-response-invalid")
    return value


def _timestamp(value):
    value = _text(value, 80)
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError()
    except (ValueError, OverflowError):
        raise ProviderError("contacts-response-invalid") from None
    return value


def _source(source, pinned):
    if (
        type(source) is not dict
        or not {"type", "id"} <= set(source)
        or set(source) - {"type", "id", "etag", "updateTime"}
        or source["type"] != "CONTACT"
        or not _matches(source["id"], _SOURCE_ID)
        or source["id"] != pinned
    ):
        raise ProviderError("contacts-source-mismatch")
    result = {"source_id": pinned, "source_type": "CONTACT"}
    if "etag" in source:
        result["source_etag"] = _text(source["etag"], 256)
    if "updateTime" in source:
        result["source_updated_at"] = _timestamp(source["updateTime"])
    return result


def _field_metadata(item, pinned, expected_source):
    meta = item.get("metadata")
    if (
        type(meta) is not dict
        or "source" not in meta
        or set(meta) - {"source", "primary", "sourcePrimary", "verified"}
        or any(type(meta[key]) is not bool for key in ("primary", "sourcePrimary", "verified") if key in meta)
    ):
        raise ProviderError("contacts-source-mismatch")
    source = _source(meta["source"], pinned)
    for key in ("source_etag", "source_updated_at"):
        if key in source and key in expected_source and source[key] != expected_source[key]:
            raise ProviderError("contacts-source-mismatch")
    # Do not expose flags that could imply the field is preferred, verified
    # as today's recipient, or authorized by the owner.


def _rows(value, field_name, limit, pinned, expected_source):
    result = value.get(field_name, [])
    if type(result) is not list or len(result) > limit or any(type(row) is not dict for row in result):
        raise ProviderError("contacts-response-limit")
    for row in result:
        _field_metadata(row, pinned, expected_source)
    return result


_NAME_FIELDS = {
    "metadata",
    "displayName",
    "displayNameLastFirst",
    "unstructuredName",
    "familyName",
    "givenName",
    "middleName",
    "honorificPrefix",
    "honorificSuffix",
    "phoneticFullName",
    "phoneticFamilyName",
    "phoneticGivenName",
    "phoneticMiddleName",
    "phoneticHonorificPrefix",
    "phoneticHonorificSuffix",
}


def _metadata_projection(value, selected, pinned, *, admission=False):
    if (
        type(value) is not dict
        or set(value)
        - (
            {"resourceName", "etag", "metadata"}
            if admission
            else {"resourceName", "etag", "metadata", "names", "emailAddresses", "phoneNumbers"}
        )
        or value.get("resourceName") != selected
        or resource_name(value.get("resourceName")) != selected
    ):
        raise ProviderError("contacts-result-mismatch")
    etag = _text(value.get("etag"), 256)
    metadata = value.get("metadata")
    if (
        type(metadata) is not dict
        or "sources" not in metadata
        or set(metadata)
        - {"sources", "previousResourceNames", "linkedPeopleResourceNames", "deleted", "objectType"}
        or type(metadata["sources"]) is not list
        or len(metadata["sources"]) != 1
        or any(
            metadata[key] != []
            for key in ("previousResourceNames", "linkedPeopleResourceNames")
            if key in metadata
        )
        or ("deleted" in metadata and metadata["deleted"] is not False)
        or ("objectType" in metadata and metadata["objectType"] != "PERSON")
    ):
        raise ProviderError("contacts-source-mismatch")
    return etag, _source(metadata["sources"][0], pinned)


def _contact_projection(value, selected, pinned):
    etag, source = _metadata_projection(value, selected, pinned)
    names = []
    for row in _rows(value, "names", 1, pinned, source):
        if set(row) - _NAME_FIELDS or "displayName" not in row:
            raise ProviderError("contacts-response-invalid")
        names.append(_text(row["displayName"], 256))
    emails, phones = [], []
    for row in _rows(value, "emailAddresses", MAX_VALUES, pinned, source):
        if set(row) - {"metadata", "value", "type", "formattedType", "displayName"}:
            raise ProviderError("contacts-response-invalid")
        projected = {"value": _text(row.get("value"), 320)}
        if "type" in row:
            projected["label"] = _text(row["type"], 80)
        emails.append(projected)
    for row in _rows(value, "phoneNumbers", MAX_VALUES, pinned, source):
        if set(row) - {"metadata", "value", "canonicalForm", "type", "formattedType"}:
            raise ProviderError("contacts-response-invalid")
        projected = {"value": _text(row.get("value"), 256)}
        if "type" in row:
            projected["label"] = _text(row["type"], 80)
        if "canonicalForm" in row:
            if not _matches(row["canonicalForm"], _E164):
                raise ProviderError("contacts-response-invalid")
            projected["provider_canonical_form"] = row["canonicalForm"]
        phones.append(projected)
    return {
        "person_etag": etag,
        "contact_source": source,
        "contact": {"names": names, "emails": emails, "phones": phones},
    }


class GoogleContactsConnector:
    """Fixed authorized GETs; no discovery, write, refresh, auto-import or fallback."""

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
            not _matches(account_id, _ACCOUNT)
            or not _matches(subject, _SUBJECT)
            or type(revision) is not int
            or revision <= 0
            or type(account_epoch) is not int
            or account_epoch < 0
            or not all(callable(value) for value in (load_grant, clock, monotonic))
        ):
            raise ProviderError("contacts-connection-invalid")
        self.account_id, self.subject, self.revision, self.account_epoch = (
            account_id,
            subject,
            revision,
            account_epoch,
        )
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
            raise ProviderError("contacts-read-deadline")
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
            raise ProviderError("contacts-connection-unavailable") from None
        if (
            type(grant) is not ContactsGrant
            or grant.namespace != NAMESPACE
            or grant.account_id != self.account_id
            or grant.subject != self.subject
            or type(grant.revision) is not int
            or grant.revision != self.revision
            or type(grant.account_epoch) is not int
            or grant.account_epoch != self.account_epoch
            or (expected is not None and grant != expected)
        ):
            raise ProviderError("contacts-connection-changed")
        if type(grant.scopes) is not frozenset or grant.scopes != SCOPES:
            raise ProviderError("contacts-scope-missing-or-unapproved")
        if selected not in admitted_contacts(grant.contacts):
            raise ProviderError("contacts-resource-not-admitted")
        if (
            type(grant.access_token) is not str
            or not 1 <= len(grant.access_token) <= 4096
            or not _TOKEN.fullmatch(grant.access_token)
        ):
            raise ProviderError("contacts-credential-invalid")
        now = self._clock()
        if (
            type(grant.expires_at) not in (int, float)
            or not math.isfinite(grant.expires_at)
            or type(now) not in (int, float)
            or not math.isfinite(now)
            or grant.expires_at <= now
        ):
            raise ProviderError("contacts-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        return grant, self._remaining(deadline)

    def _get(self, kind, selected, grant, authorized, deadline):
        # No caller-supplied URL, query or arbitrary API method reaches transport.
        _, remaining = self._checkpoint(selected, authorized, deadline, grant)
        if kind == "identity":
            url, params = USERINFO_URL, {}
        elif kind in ("contact", "admission-contact"):
            url, params = (
                API + resource_name(selected, argument=True),
                {"personFields": FIELDS if kind == "contact" else "metadata", "sources": SOURCE_TYPE},
            )
        else:
            raise ProviderError("contacts-unsupported-read")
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
                code = {
                    401: "contacts-reconnect-required",
                    403: "contacts-access-denied",
                    404: "contacts-not-found",
                    429: "contacts-rate-limited",
                }.get(response.status_code, "contacts-http-error")
                raise ProviderError(code)
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("contacts-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self._remaining(deadline)
                if type(chunk) is not bytes:
                    raise ProviderError("contacts-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("contacts-response-limit")
                chunks.append(chunk)
            raw = b"".join(chunks)
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict:
                raise ProviderError("contacts-response-invalid")
        except requests.RequestException:
            raise ProviderError("contacts-network-error") from None
        except (ValueError, UnicodeError, RecursionError, TypeError, AttributeError):
            raise ProviderError("contacts-response-invalid") from None
        finally:
            if response is not None:
                try:
                    response.close()
                except Exception:
                    pass
        self._checkpoint(selected, authorized, deadline, grant)
        return value, {"sha256": sha256(raw).hexdigest(), "retrieved_at": _utc(self._clock())}

    def _identity(self, selected, grant, authorized, deadline):
        value, proof = self._get("identity", selected, grant, authorized, deadline)
        if (
            type(value.get("sub")) is not str
            or value["sub"] != grant.subject
            or value.get("email_verified") is not True
        ):
            raise ProviderError("contacts-identity-mismatch")
        return proof

    def execute(self, operation, args, operation_id, authorized):
        selected = canonical_arguments(operation, args)["resource_name"]
        deadline = self._monotonic() + MAX_SECONDS
        grant, _ = self._checkpoint(selected, authorized, deadline)
        pinned = admitted_contacts(grant.contacts)[selected]
        identity_before = self._identity(selected, grant, authorized, deadline)
        value, contact_proof = self._get("contact", selected, grant, authorized, deadline)
        projection = _contact_projection(value, selected, pinned)
        identity_after = self._identity(selected, grant, authorized, deadline)
        self._checkpoint(selected, authorized, deadline, grant)
        return Evidence(
            PROVIDER,
            operation,
            selected,
            _utc(self._clock()),
            projection
            | {
                "resource_name": selected,
                "contact_source_id": pinned,
                "account_id": self.account_id,
                "google_subject": self.subject,
                "grant_namespace": NAMESPACE,
                "connection_revision": self.revision,
                "admission_epoch": self.account_epoch,
                "account_epoch": self.account_epoch,
                "untrusted_content": True,
                "source": SOURCE,
                "contact_verified": False,
                "recipient_bound": False,
                "recipient_authorized": False,
                "auto_import": False,
                "field_mask": FIELDS,
                "source_mask": SOURCE_TYPE,
                "identity_before": identity_before,
                "contact_response": contact_proof,
                "identity_after": identity_after,
            },
        )


def _check_proof(value):
    if (
        type(value) is not dict
        or set(value) != {"sha256", "retrieved_at"}
        or not _matches(value["sha256"], _HASH)
    ):
        raise ValueError()
    _timestamp(value["retrieved_at"])


def _check_projection(data):
    _text(data["person_etag"], 256)
    source = data["contact_source"]
    if (
        type(source) is not dict
        or not {"source_id", "source_type"} <= set(source)
        or set(source) - {"source_id", "source_type", "source_etag", "source_updated_at"}
        or source["source_id"] != data["contact_source_id"]
        or source["source_type"] != "CONTACT"
    ):
        raise ValueError()
    if "source_etag" in source:
        _text(source["source_etag"], 256)
    if "source_updated_at" in source:
        _timestamp(source["source_updated_at"])
    contact = data["contact"]
    if type(contact) is not dict or set(contact) != {"names", "emails", "phones"}:
        raise ValueError()
    names, emails, phones = contact["names"], contact["emails"], contact["phones"]
    if type(names) is not list or len(names) > 1:
        raise ValueError()
    for name in names:
        _text(name, 256)
    for values, limit, extra in (
        (emails, 320, {"label"}),
        (phones, 256, {"label", "provider_canonical_form"}),
    ):
        if type(values) is not list or len(values) > MAX_VALUES:
            raise ValueError()
        for row in values:
            if type(row) is not dict or "value" not in row or set(row) - ({"value"} | extra):
                raise ValueError()
            _text(row["value"], limit)
            if "label" in row:
                _text(row["label"], 80)
            if "provider_canonical_form" in row and not _matches(row["provider_canonical_form"], _E164):
                raise ValueError()
    return len(emails), len(phones)


def _receipt_counts(data, selected):
    required = {
        "person_etag",
        "contact_source",
        "contact",
        "resource_name",
        "contact_source_id",
        "account_id",
        "google_subject",
        "grant_namespace",
        "connection_revision",
        "admission_epoch",
        "account_epoch",
        "untrusted_content",
        "source",
        "contact_verified",
        "recipient_bound",
        "recipient_authorized",
        "auto_import",
        "field_mask",
        "source_mask",
        "identity_before",
        "contact_response",
        "identity_after",
    }
    if (
        type(data) is not dict
        or not required <= set(data)
        or set(data) - (required | {"task_epoch"})
        or ("task_epoch" in data and (type(data["task_epoch"]) is not int or data["task_epoch"] < 0))
        or data.get("resource_name") != selected
        or not _matches(data.get("contact_source_id"), _SOURCE_ID)
        or not _matches(data.get("account_id"), _ACCOUNT)
        or not _matches(data.get("google_subject"), _SUBJECT)
        or data.get("grant_namespace") != NAMESPACE
        or data.get("source") != SOURCE
        or type(data.get("connection_revision")) is not int
        or data["connection_revision"] <= 0
        or type(data.get("admission_epoch")) is not int
        or data["admission_epoch"] < 0
        or type(data.get("account_epoch")) is not int
        or data["account_epoch"] != data["admission_epoch"]
        or data.get("untrusted_content") is not True
        or data.get("field_mask") != FIELDS
        or data.get("source_mask") != SOURCE_TYPE
        or any(
            data.get(key) is not False
            for key in ("contact_verified", "recipient_bound", "recipient_authorized", "auto_import")
        )
    ):
        raise ValueError()
    for key in ("identity_before", "contact_response", "identity_after"):
        _check_proof(data[key])
    return _check_projection(data)


def render_contacts_receipt(operation, args, evidence, *, profile="friend"):
    """Verified read counts only; raw contact strings never enter routine reply."""
    try:
        if type(evidence) is dict:
            evidence = Evidence(**evidence)
        selected = canonical_arguments(operation, args)["resource_name"]
        if (
            not isinstance(evidence, Evidence)
            or evidence.provider != PROVIDER
            or evidence.operation != operation
            or evidence.external_id != selected
            or evidence.verified is not True
            or type(evidence.data) is not dict
        ):
            return None
        _timestamp(evidence.retrieved_at)
        emails, phones = _receipt_counts(evidence.data, selected)
        lead = "Retrieved" if profile == "robotic" else "I retrieved"
        return f"{lead} the exact saved Google contact record: {emails} email field{'s' if emails != 1 else ''} and {phones} phone field{'s' if phones != 1 else ''}. The details are in activity. No recipient was selected or authorized."
    except (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return None
