"""One independently admitted immutable Outlook personal contact metadata read.

Exact delegated Graph GET only; no contact discovery, notes, addresses, email,
phone numbers, photos, imports, writes, recipient authority or token refresh.
Returned literal metadata is transient-only, never model context or durable audit.
"""

from dataclasses import dataclass, field
from hashlib import sha256
import json
import math
import time
from urllib.parse import quote

import requests

from .contracts import Evidence, ProviderError
from .google import _schema, _string, _validate, _unique_json_object, _reject_json_constant
from . import microsoft_todo_provider as graph

NAMESPACE = "outlook-contacts-read"
PROVIDER = "outlook-contacts"
API = "https://graph.microsoft.com/v1.0"
CONTACT_GET = "outlook-contacts.contact.get"
USER_READ = "User.Read"
CONTACTS_READ = "Contacts.Read"
SCOPES = frozenset({USER_READ, CONTACTS_READ})
PERSONAL_TENANT = graph.PERSONAL_TENANT
SOURCE = "Microsoft Graph v1.0 delegated exact immutable owner mailbox contact GET; literal metadata only"
RETENTION = "transient-only"
MAX_CONTACTS = 20
MAX_RESPONSE = 65536
MAX_SECONDS = 30.0
MAX_ID = graph.MAX_ID
MAX_TOKEN = graph.MAX_TOKEN
MAX_LABEL = 512
_TOKEN = graph._TOKEN
_GUID = graph._GUID
_FIELDS = {
    "displayName": "display_name",
    "givenName": "given_name",
    "surname": "surname",
    "companyName": "company_name",
    "jobTitle": "job_title",
}
CONTACT_FIELDS = "id," + ",".join(_FIELDS)
IMMUTABLE_PREFERENCE = 'IdType="ImmutableId"'
CAPABILITIES = {
    CONTACT_GET: {
        "description": "Read one exact independently admitted Outlook contact ID for basic name, company and job title metadata only. No email address, phone, notes, contact lookup, import, or recipient authority.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema(
            {"contact_id": _string(MAX_ID, pattern=r"^[A-Za-z0-9_+/-]{1,510}={0,2}$")}, ["contact_id"]
        ),
    }
}


def principal_id(value):
    try:
        return graph.principal_id(value)
    except ProviderError:
        raise ProviderError("outlook-contacts-identity-invalid") from None


def contact_id(value, *, argument=False):
    try:
        return graph.list_id(value, argument=argument)
    except ProviderError:
        raise ProviderError(
            "invalid-arguments" if argument else "outlook-contacts-response-invalid"
        ) from None


def admitted_ids(rows):
    if type(rows) is not tuple or not 1 <= len(rows) <= MAX_CONTACTS:
        raise ProviderError("outlook-contacts-admission-invalid")
    try:
        selected = frozenset(contact_id(row, argument=True) for row in rows)
    except ProviderError:
        raise ProviderError("outlook-contacts-admission-invalid") from None
    if len(selected) != len(rows):
        raise ProviderError("outlook-contacts-admission-invalid")
    return selected


@dataclass(frozen=True)
class OutlookContactsGrant:
    namespace: str
    account_id: str
    subject: str
    tenant_id: str
    revision: int
    account_epoch: int
    scopes: frozenset[str]
    contact_ids: tuple[str, ...]
    access_token: str = field(repr=False)
    expires_at: float


def canonical_arguments(operation, args):
    if type(operation) is not str or operation != CONTACT_GET:
        raise ProviderError("unsupported-capability")
    _validate(args, CAPABILITIES[operation]["parameters"])
    return {"contact_id": contact_id(args["contact_id"], argument=True)}


def _text(value, limit, *, empty=False):
    try:
        return graph._text(value, limit, empty=empty)
    except ProviderError:
        raise ProviderError("outlook-contacts-response-invalid") from None


def _timestamp(value):
    try:
        return graph._timestamp(value)
    except ProviderError:
        raise ProviderError("outlook-contacts-response-invalid") from None


def _utc(now):
    return graph._utc(now)


def _annotation(value):
    for key, limit in (("@odata.context", 4096), ("@odata.etag", 512)):
        if key in value:
            _text(value[key], limit)


def _contact(value, selected):
    if (
        type(value) is not dict
        or set(value) - ({"id", *list(_FIELDS), "@odata.context", "@odata.type", "@odata.etag"})
        or value.get("@odata.type", "#microsoft.graph.contact") != "#microsoft.graph.contact"
        or contact_id(value.get("id")) != selected
    ):
        raise ProviderError("outlook-contacts-id-mismatch")
    _annotation(value)
    return {"contact_id": selected} | {
        name: None if value.get(key) is None else _text(value[key], MAX_LABEL, empty=True)
        for key, name in _FIELDS.items()
    }


class OutlookContactsConnector:
    def __init__(
        self,
        account_id,
        subject,
        tenant_id,
        revision,
        account_epoch,
        load_grant,
        *,
        transient_output=False,
        session=None,
        clock=time.time,
        monotonic=time.monotonic,
    ):
        if transient_output is not True:
            raise ProviderError("outlook-contacts-transient-host-required")
        if (
            type(account_id) is not str
            or not graph._ACCOUNT.fullmatch(account_id)
            or principal_id(subject) != subject
            or principal_id(tenant_id) != tenant_id
            or type(revision) is not int
            or revision <= 0
            or type(account_epoch) is not int
            or account_epoch < 0
            or not all(callable(x) for x in (load_grant, clock, monotonic))
        ):
            raise ProviderError("outlook-contacts-connection-invalid")
        self.account_id, self.subject, self.tenant_id = account_id, subject, tenant_id
        self.revision, self.account_epoch = revision, account_epoch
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
            raise ProviderError("outlook-contacts-read-deadline")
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
            raise ProviderError("outlook-contacts-connection-unavailable") from None
        if (
            type(grant) is not OutlookContactsGrant
            or grant.namespace != NAMESPACE
            or grant.account_id != self.account_id
            or grant.subject != self.subject
            or grant.tenant_id != self.tenant_id
            or type(grant.revision) is not int
            or grant.revision != self.revision
            or type(grant.account_epoch) is not int
            or grant.account_epoch != self.account_epoch
            or expected is not None
            and grant != expected
        ):
            raise ProviderError("outlook-contacts-connection-changed")
        if type(grant.scopes) is not frozenset or grant.scopes != SCOPES:
            raise ProviderError("outlook-contacts-scope-missing-or-unapproved")
        if selected not in admitted_ids(grant.contact_ids):
            raise ProviderError("outlook-contacts-not-admitted")
        if (
            type(grant.access_token) is not str
            or not 8 <= len(grant.access_token) <= MAX_TOKEN
            or not _TOKEN.fullmatch(grant.access_token)
        ):
            raise ProviderError("outlook-contacts-credential-invalid")
        now = self._clock()
        if (
            type(now) not in (float, int)
            or not math.isfinite(now)
            or type(grant.expires_at) not in (float, int)
            or not math.isfinite(grant.expires_at)
            or not now < grant.expires_at <= 253402300799
        ):
            raise ProviderError("outlook-contacts-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        return grant, self._remaining(deadline)

    def _get(self, kind, selected, grant, authorized, deadline):
        _, remaining = self._checkpoint(selected, authorized, deadline, grant)
        if kind == "me":
            url, params = API + "/me", {"$select": "id"}
        elif kind == "organization" and grant.tenant_id != PERSONAL_TENANT:
            url, params = API + "/organization", {"$select": "id"}
        elif kind == "contact":
            url, params = (
                API + "/me/contacts/" + quote(contact_id(selected, argument=True), safe=""),
                {"$select": CONTACT_FIELDS},
            )
        else:
            raise ProviderError("outlook-contacts-unsupported-read")
        headers = {
            "Authorization": "Bearer " + grant.access_token,
            "Accept": "application/json",
            "Accept-Encoding": "identity",
        }
        if kind == "contact":
            headers["Prefer"] = IMMUTABLE_PREFERENCE
        response = None
        try:
            if isinstance(self._session, requests.Session):
                self._session.cookies.clear()
            response = self._session.request(
                "GET",
                url,
                params=params,
                headers=headers,
                timeout=(min(5.0, remaining), min(10.0, remaining)),
                allow_redirects=False,
                stream=True,
            )
            status = response.status_code
            if type(status) is not int or status != 200:
                code = (
                    {
                        401: "outlook-contacts-reconnect-required",
                        403: "outlook-contacts-access-denied",
                        404: "outlook-contacts-resource-unavailable",
                        410: "outlook-contacts-resource-unavailable",
                        429: "outlook-contacts-rate-limited",
                    }.get(status, "outlook-contacts-http-error")
                    if type(status) is int
                    else "outlook-contacts-http-error"
                )
                raise ProviderError(code)
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("outlook-contacts-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self._remaining(deadline)
                if type(chunk) is not bytes:
                    raise ProviderError("outlook-contacts-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("outlook-contacts-response-limit")
                chunks.append(chunk)
            raw = b"".join(chunks)
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict:
                raise ProviderError("outlook-contacts-response-invalid")
            proof = {"sha256": sha256(raw).hexdigest(), "retrieved_at": _utc(self._clock())}
            request_id = response.headers.get("request-id")
            if (
                type(request_id) is str
                and _GUID.fullmatch(request_id)
                and request_id.replace("-", "") != "0" * 32
            ):
                proof["request_id"] = request_id.lower()
        except requests.RequestException:
            raise ProviderError("outlook-contacts-network-error") from None
        except (ValueError, TypeError, AttributeError, UnicodeError, RecursionError, OverflowError):
            raise ProviderError("outlook-contacts-response-invalid") from None
        finally:
            if response is not None:
                try:
                    response.close()
                except Exception:
                    pass
        self._checkpoint(selected, authorized, deadline, grant)
        return value, proof

    def _identity(self, selected, grant, authorized, deadline):
        user, me = self._get("me", selected, grant, authorized, deadline)
        if set(user) - {"id", "@odata.context"} or principal_id(user.get("id")) != grant.subject:
            raise ProviderError("outlook-contacts-identity-mismatch")
        _annotation(user)
        organization = None
        if grant.tenant_id != PERSONAL_TENANT:
            value, organization = self._get("organization", selected, grant, authorized, deadline)
            rows = value.get("value")
            if (
                set(value) - {"value", "@odata.context"}
                or type(rows) is not list
                or len(rows) != 1
                or type(rows[0]) is not dict
                or set(rows[0]) != {"id"}
                or principal_id(rows[0]["id"]) != grant.tenant_id
            ):
                raise ProviderError("outlook-contacts-tenant-mismatch")
            _annotation(value)
        return {"me": me, "organization": organization}

    def execute(self, operation, args, operation_id, authorized):
        selected = canonical_arguments(operation, args)["contact_id"]
        deadline = self._monotonic() + MAX_SECONDS
        grant, _ = self._checkpoint(selected, authorized, deadline)
        identity_before = self._identity(selected, grant, authorized, deadline)
        raw, contact_response = self._get("contact", selected, grant, authorized, deadline)
        contact = _contact(raw, selected)
        identity_after = self._identity(selected, grant, authorized, deadline)
        self._checkpoint(selected, authorized, deadline, grant)
        return Evidence(
            PROVIDER,
            operation,
            selected,
            _utc(self._clock()),
            {
                "contact_id": selected,
                "contact": contact,
                "contact_response": contact_response,
                "contact_fields": CONTACT_FIELDS,
                "account_id": self.account_id,
                "microsoft_subject": self.subject,
                "microsoft_tenant_id": self.tenant_id,
                "tenant_verification": "personal-tenant-attestation-and-me"
                if self.tenant_id == PERSONAL_TENANT
                else "organization-id-bracketed",
                "grant_namespace": NAMESPACE,
                "connection_revision": self.revision,
                "admission_epoch": self.account_epoch,
                "account_epoch": self.account_epoch,
                "source": SOURCE,
                "untrusted_content": True,
                "identity_before": identity_before,
                "identity_after": identity_after,
                "metadata_retention": RETENTION,
                "email_addresses_retrieved": False,
                "phone_numbers_retrieved": False,
                "postal_addresses_retrieved": False,
                "notes_retrieved": False,
                "photos_retrieved": False,
                "recipient_authorized": False,
                "auto_import": False,
            },
        )


def _check_identity(value, tenant):
    if type(value) is not dict or set(value) != {"me", "organization"}:
        raise ValueError()
    graph._check_source(value["me"])
    if tenant == PERSONAL_TENANT:
        if value["organization"] is not None:
            raise ValueError()
    else:
        graph._check_source(value["organization"])


def _receipt_counts(operation, args, data):
    selected = canonical_arguments(operation, args)["contact_id"]
    negatives = {
        "email_addresses_retrieved",
        "phone_numbers_retrieved",
        "postal_addresses_retrieved",
        "notes_retrieved",
        "photos_retrieved",
        "recipient_authorized",
        "auto_import",
    }
    required = {
        "contact_id",
        "contact",
        "contact_response",
        "contact_fields",
        "account_id",
        "microsoft_subject",
        "microsoft_tenant_id",
        "tenant_verification",
        "grant_namespace",
        "connection_revision",
        "admission_epoch",
        "account_epoch",
        "source",
        "untrusted_content",
        "identity_before",
        "identity_after",
        "metadata_retention",
    } | negatives
    if (
        type(data) is not dict
        or not required <= set(data)
        or set(data) - required - {"task_epoch"}
        or ("task_epoch" in data and (type(data["task_epoch"]) is not int or data["task_epoch"] < 0))
        or data["contact_id"] != selected
        or data["contact_fields"] != CONTACT_FIELDS
        or data["source"] != SOURCE
        or data["metadata_retention"] != RETENTION
        or data["grant_namespace"] != NAMESPACE
        or data["untrusted_content"] is not True
        or type(data["account_id"]) is not str
        or not graph._ACCOUNT.fullmatch(data["account_id"])
        or principal_id(data["microsoft_subject"]) != data["microsoft_subject"]
        or principal_id(data["microsoft_tenant_id"]) != data["microsoft_tenant_id"]
        or type(data["connection_revision"]) is not int
        or data["connection_revision"] <= 0
        or type(data["admission_epoch"]) is not int
        or data["admission_epoch"] < 0
        or type(data["account_epoch"]) is not int
        or data["account_epoch"] != data["admission_epoch"]
        or data["tenant_verification"]
        != (
            "personal-tenant-attestation-and-me"
            if data["microsoft_tenant_id"] == PERSONAL_TENANT
            else "organization-id-bracketed"
        )
        or any(data[key] is not False for key in negatives)
    ):
        raise ValueError()
    for key in ("identity_before", "identity_after"):
        _check_identity(data[key], data["microsoft_tenant_id"])
    graph._check_source(data["contact_response"])
    contact = data["contact"]
    if (
        type(contact) is not dict
        or set(contact) != {"contact_id", *_FIELDS.values()}
        or contact["contact_id"] != selected
    ):
        raise ValueError()
    for key in _FIELDS.values():
        if contact[key] is not None:
            _text(contact[key], MAX_LABEL, empty=True)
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
        or evidence.external_id != canonical_arguments(operation, args)["contact_id"]
        or evidence.verified is not True
    ):
        raise ValueError()
    _timestamp(evidence.retrieved_at)
    _receipt_counts(operation, args, evidence.data)
    return evidence


_RECEIPT_ERRORS = (ProviderError, ValueError, TypeError, KeyError, AttributeError, OverflowError)


def transient_display(operation, args, evidence):
    try:
        checked = _validated_evidence(operation, args, evidence)
        return {
            "metadata_retention": RETENTION,
            "contact": {key: checked.data["contact"][key] for key in _FIELDS.values()},
            "recipient_authorized": False,
            "auto_import": False,
        }
    except _RECEIPT_ERRORS:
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
    except _RECEIPT_ERRORS:
        return None


def render_outlook_contacts_receipt(operation, args, evidence, *, profile="friend"):
    try:
        _validated_evidence(operation, args, evidence)
        return "I checked the contact's basic metadata. No contact details were imported or authorized as a recipient."
    except _RECEIPT_ERRORS:
        return None
