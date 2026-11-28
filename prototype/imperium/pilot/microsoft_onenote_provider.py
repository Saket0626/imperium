"""OneNote metadata only, exact independent admission and transient display."""

from dataclasses import dataclass, field
from hashlib import sha256
import json
import math
import re
import time
from urllib.parse import quote

import requests

from .contracts import Evidence, ProviderError
from .google import _schema, _string, _validate, _unique_json_object, _reject_json_constant
from . import microsoft_todo_provider as graph


NAMESPACE = "microsoft-onenote-read"
PROVIDER = "microsoft-onenote"
API = "https://graph.microsoft.com/v1.0"
NOTEBOOK_GET = "onenote.notebook.get"
SECTION_GET = "onenote.section.get"
PAGES_LIST = "onenote.pages.list"
SCOPES = frozenset({"User.Read", "Notes.Read"})
PERSONAL_TENANT = graph.PERSONAL_TENANT
SOURCE = "authenticated Microsoft Graph v1.0 delegated OneNote metadata GET; independently admitted unshared owned notebook and exact section"
RETENTION = "transient-only"
MAX_TARGETS = 20
MAX_RESULTS = 25
DEFAULT_RESULTS = 10
MAX_RESPONSE = 262144
MAX_SECONDS = 45.0
MAX_ID = 512
# Keep paired IDs within the host's exact durable review envelope, including
# operation and JSON argument names. A provider-valid oversized pair cannot
# become an admitted target that the Studio cannot review.
MAX_PAIR_ID_LENGTH = 900
MAX_TOKEN = graph.MAX_TOKEN
MAX_NAME = 4096
PREVIEW = 512
_ACCOUNT = re.compile(r"[A-Za-z0-9_-]{1,128}\Z", re.ASCII)
_ID_PATTERN = r"[A-Za-z0-9_!-]{1,512}"
_ID = re.compile(_ID_PATTERN + r"\Z", re.ASCII)
_TOKEN = graph._TOKEN
_GUID = graph._GUID
NOTEBOOK_FIELDS = "id,displayName,isShared,userRole,lastModifiedDateTime"
SECTION_FIELDS = "id,displayName,lastModifiedDateTime"
SECTION_EXPAND = "parentNotebook(select=id)"
PAGE_FIELDS = "id,title,lastModifiedDateTime"
PAGE_EXPAND = "parentNotebook(select=id),parentSection(select=id)"
_ID_SCHEMA = _string(MAX_ID, pattern="^" + _ID_PATTERN + "$")
_NOTEBOOK_ARGS = {"notebook_id": _ID_SCHEMA}
_SECTION_ARGS = _NOTEBOOK_ARGS | {"section_id": _ID_SCHEMA}
CAPABILITIES = {
    NOTEBOOK_GET: {
        "description": "Read metadata of one exact admitted unshared owner-level OneNote notebook. No contents or writes.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema(_NOTEBOOK_ARGS, ["notebook_id"]),
    },
    SECTION_GET: {
        "description": "Read metadata of one exact admitted OneNote section within an exact owned unshared notebook. No contents or writes.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema(_SECTION_ARGS, ["notebook_id", "section_id"]),
    },
    PAGES_LIST: {
        "description": "Read one bounded first page of page titles and modification times in one exact admitted OneNote section within an owned unshared notebook. No page body, previews, resources or writes.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema(
            _SECTION_ARGS | {"max_results": {"type": "integer", "minimum": 1, "maximum": MAX_RESULTS}},
            ["notebook_id", "section_id"],
        ),
    },
}


def principal_id(value):
    try:
        return graph.principal_id(value)
    except ProviderError:
        raise ProviderError("onenote-identity-invalid") from None


def opaque_id(value, *, argument=False):
    if (
        type(value) is not str
        or not _ID.fullmatch(value)
        or value.casefold()
        in {
            "me",
            "root",
            "notebooks",
            "sections",
            "pages",
            "content",
            "preview",
            "resources",
            "recent",
            "default",
            "sectiongroups",
        }
    ):
        raise ProviderError("invalid-arguments" if argument else "onenote-id-invalid")
    return value


@dataclass(frozen=True)
class SectionBinding:
    notebook_id: str
    section_id: str


def admitted_targets(notebooks, sections):
    if (
        type(notebooks) is not tuple
        or not 1 <= len(notebooks) <= MAX_TARGETS
        or type(sections) is not tuple
        or len(sections) > MAX_TARGETS
    ):
        raise ProviderError("onenote-admission-invalid")
    selected = {opaque_id(row) for row in notebooks}
    if len(selected) != len(notebooks):
        raise ProviderError("onenote-admission-invalid")
    bindings = {}
    for row in sections:
        if type(row) is not SectionBinding:
            raise ProviderError("onenote-admission-invalid")
        nb, section = opaque_id(row.notebook_id), opaque_id(row.section_id)
        if nb not in selected or section in bindings or len(nb) + len(section) > MAX_PAIR_ID_LENGTH:
            raise ProviderError("onenote-admission-invalid")
        bindings[section] = nb
    return selected, bindings


@dataclass(frozen=True)
class OneNoteGrant:
    namespace: str
    account_id: str
    subject: str
    tenant_id: str
    revision: int
    account_epoch: int
    scopes: frozenset[str]
    notebooks: tuple[str, ...]
    sections: tuple[SectionBinding, ...]
    access_token: str = field(repr=False)
    expires_at: float = 0.0


def canonical_arguments(operation, args):
    if type(operation) is not str or operation not in CAPABILITIES:
        raise ProviderError("unsupported-capability")
    _validate(args, CAPABILITIES[operation]["parameters"])
    result = {"notebook_id": opaque_id(args["notebook_id"], argument=True)}
    if operation != NOTEBOOK_GET:
        result["section_id"] = opaque_id(args["section_id"], argument=True)
        if len(result["notebook_id"]) + len(result["section_id"]) > MAX_PAIR_ID_LENGTH:
            raise ProviderError("invalid-arguments")
    if operation == PAGES_LIST:
        limit = args.get("max_results", DEFAULT_RESULTS)
        if type(limit) is not int or not 1 <= limit <= MAX_RESULTS:
            raise ProviderError("invalid-arguments")
        result["max_results"] = limit
    return result


def _admitted(grant, selected):
    notebooks, sections = admitted_targets(grant.notebooks, grant.sections)
    return selected["notebook_id"] in notebooks and (
        "section_id" not in selected or sections.get(selected["section_id"]) == selected["notebook_id"]
    )


def _text(value, limit, *, empty=False):
    try:
        return graph._text(value, limit, empty=empty)
    except ProviderError:
        raise ProviderError("onenote-response-invalid") from None


def _timestamp(value):
    try:
        return graph._timestamp(value)
    except ProviderError:
        raise ProviderError("onenote-response-invalid") from None


def _utc(now):
    try:
        return graph._utc(now)
    except ProviderError:
        raise ProviderError("onenote-clock-unavailable") from None


def _integer(value, maximum):
    if type(value) is not int or not 0 <= value <= maximum:
        raise ProviderError("onenote-response-invalid")
    return value


def _annotation(value):
    if "@odata.context" in value:
        _text(value["@odata.context"], 4096)
    if "@odata.etag" in value:
        _text(value["@odata.etag"], 512)


def _label(value):
    value = _text(value, MAX_NAME, empty=True)
    return {"text": value[:PREVIEW], "characters": len(value), "truncated": len(value) > PREVIEW}


def _entity(value, fields):
    if (
        type(value) is not dict
        or not set(fields) <= set(value)
        or set(value) - set(fields) - {"@odata.context", "@odata.etag"}
    ):
        raise ProviderError("onenote-response-invalid")
    _annotation(value)


def _parent(value, expected):
    _entity(value, {"id"})
    if opaque_id(value["id"]) != expected:
        raise ProviderError("onenote-membership-mismatch")


def _notebook(value, selected):
    _entity(value, {"id", "displayName", "userRole", "isShared", "lastModifiedDateTime"})
    if (
        opaque_id(value["id"]) != selected
        or type(value["userRole"]) is not str
        or value["userRole"].casefold() != "owner"
        or value["isShared"] is not False
    ):
        raise ProviderError("onenote-notebook-owner-mismatch")
    return {
        "notebook_id": selected,
        "name": _text(value["displayName"], MAX_NAME, empty=True),
        "modified_at": _timestamp(value["lastModifiedDateTime"]),
        "user_role": "owner",
        "is_shared": False,
    }


def _section(value, notebook, selected):
    _entity(value, {"id", "displayName", "lastModifiedDateTime", "parentNotebook"})
    if opaque_id(value["id"]) != selected:
        raise ProviderError("onenote-section-mismatch")
    _parent(value["parentNotebook"], notebook)
    return {
        "notebook_id": notebook,
        "section_id": selected,
        "name": _text(value["displayName"], MAX_NAME, empty=True),
        "modified_at": _timestamp(value["lastModifiedDateTime"]),
    }


def _projection(value):
    return value | {"name": _label(value["name"])}


def _coverage(continuation):
    return {
        "scope": "one-bounded-first-page-within-exact-section",
        "pages": 1,
        "order": "provider-returned",
        "continuation_reported": continuation,
        "total_verified": False,
        "atomic_snapshot": False,
        "includes_content": False,
        "includes_previews": False,
        "includes_links": False,
    }


def _page(value, notebook, section, limit):
    if (
        type(value) is not dict
        or "value" not in value
        or set(value) - {"value", "@odata.context", "@odata.nextLink"}
    ):
        raise ProviderError("onenote-page-invalid")
    _annotation(value)
    rows = value["value"]
    if type(rows) is not list or len(rows) > limit:
        raise ProviderError("onenote-response-limit")
    continuation = "@odata.nextLink" in value
    if continuation:
        _text(value["@odata.nextLink"], 8192)
    pages = []
    for row in rows:
        _entity(row, {"id", "title", "lastModifiedDateTime", "parentNotebook", "parentSection"})
        _parent(row["parentNotebook"], notebook)
        _parent(row["parentSection"], section)
        pages.append(
            {
                "page_id": opaque_id(row["id"]),
                "notebook_id": notebook,
                "section_id": section,
                "title": _label(row["title"]),
                "modified_at": _timestamp(row["lastModifiedDateTime"]),
            }
        )
    if len({row["page_id"] for row in pages}) != len(pages):
        raise ProviderError("onenote-page-invalid")
    return {
        "page_metadata": pages,
        "page_count": len(pages),
        "coverage": _coverage(continuation),
        "complete": False,
        "partial_reason": "additional-page-reported" if continuation else "bounded-first-page-only",
    }


class OneNoteConnector:
    """Fixed Graph reads, explicitly retained only in a transient host."""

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
            raise ProviderError("onenote-transient-host-required")
        if (
            type(account_id) is not str
            or not _ACCOUNT.fullmatch(account_id)
            or principal_id(subject) != subject
            or principal_id(tenant_id) != tenant_id
            or type(revision) is not int
            or revision <= 0
            or type(account_epoch) is not int
            or account_epoch < 0
            or not all(callable(value) for value in (load_grant, clock, monotonic))
        ):
            raise ProviderError("onenote-connection-invalid")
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
            raise ProviderError("onenote-read-deadline")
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
            raise ProviderError("onenote-connection-unavailable") from None
        if (
            type(grant) is not OneNoteGrant
            or grant.namespace != NAMESPACE
            or grant.account_id != self.account_id
            or grant.subject != self.subject
            or grant.tenant_id != self.tenant_id
            or type(grant.revision) is not int
            or grant.revision != self.revision
            or type(grant.account_epoch) is not int
            or grant.account_epoch != self.account_epoch
            or (expected is not None and grant != expected)
        ):
            raise ProviderError("onenote-connection-changed")
        if type(grant.scopes) is not frozenset or grant.scopes != SCOPES:
            raise ProviderError("onenote-scope-missing-or-unapproved")
        if not _admitted(grant, selected):
            raise ProviderError("onenote-target-not-admitted")
        if (
            type(grant.access_token) is not str
            or not 8 <= len(grant.access_token) <= MAX_TOKEN
            or not _TOKEN.fullmatch(grant.access_token)
        ):
            raise ProviderError("onenote-credential-invalid")
        now = self._clock()
        if (
            type(now) not in (int, float)
            or not math.isfinite(now)
            or type(grant.expires_at) not in (int, float)
            or not now < grant.expires_at <= 253402300799
            or not math.isfinite(grant.expires_at)
        ):
            raise ProviderError("onenote-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        return grant, self._remaining(deadline)

    def _get(self, kind, selected, grant, authorized, deadline, *, limit=None):
        _, remaining = self._checkpoint(selected, authorized, deadline, grant)
        if kind == "me" and limit is None:
            url, params = API + "/me", {"$select": "id"}
        elif kind == "organization" and limit is None and grant.tenant_id != PERSONAL_TENANT:
            url, params = API + "/organization", {"$select": "id"}
        elif kind == "notebook" and limit is None:
            url, params = (
                API + "/me/onenote/notebooks/" + quote(selected["notebook_id"], safe=""),
                {"$select": NOTEBOOK_FIELDS},
            )
        elif kind == "section" and limit is None and "section_id" in selected:
            url, params = (
                API + "/me/onenote/sections/" + quote(selected["section_id"], safe=""),
                {"$select": SECTION_FIELDS, "$expand": SECTION_EXPAND},
            )
        elif (
            kind == "pages" and type(limit) is int and 1 <= limit <= MAX_RESULTS and "section_id" in selected
        ):
            url, params = (
                API + "/me/onenote/sections/" + quote(selected["section_id"], safe="") + "/pages",
                {"$select": PAGE_FIELDS, "$expand": PAGE_EXPAND, "$top": str(limit)},
            )
        else:
            raise ProviderError("onenote-unsupported-read")
        headers = {
            "Authorization": "Bearer " + grant.access_token,
            "Accept": "application/json",
            "Accept-Encoding": "identity",
        }
        response = None
        try:
            if isinstance(self._session, requests.Session):
                self._session.cookies.clear()
            response = self._session.request(
                "GET",
                url,
                params=params,
                headers=headers,
                timeout=(min(5.0, remaining), min(12.0, remaining)),
                allow_redirects=False,
                stream=True,
            )
            status = response.status_code
            if type(status) is not int or status != 200:
                code = (
                    {
                        401: "onenote-reconnect-required",
                        403: "onenote-access-denied",
                        404: "onenote-resource-unavailable",
                        410: "onenote-resource-unavailable",
                        429: "onenote-rate-limited",
                    }.get(status, "onenote-http-error")
                    if type(status) is int
                    else "onenote-http-error"
                )
                raise ProviderError(code)
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("onenote-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self._checkpoint(selected, authorized, deadline, grant)
                if type(chunk) is not bytes:
                    raise ProviderError("onenote-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("onenote-response-limit")
                chunks.append(chunk)
            raw = b"".join(chunks)
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict or "error" in value:
                raise ProviderError("onenote-response-invalid")
            proof = {"sha256": sha256(raw).hexdigest(), "retrieved_at": _utc(self._clock())}
            request_id = response.headers.get("request-id")
            if (
                type(request_id) is str
                and _GUID.fullmatch(request_id)
                and request_id.replace("-", "") != "0" * 32
            ):
                proof["request_id"] = request_id.lower()
        except requests.RequestException:
            raise ProviderError("onenote-network-error") from None
        except (ValueError, TypeError, AttributeError, UnicodeError, RecursionError, OverflowError):
            raise ProviderError("onenote-response-invalid") from None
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
            raise ProviderError("onenote-identity-mismatch")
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
                raise ProviderError("onenote-tenant-mismatch")
            _annotation(value)
        return {"me": me, "organization": organization}

    def execute(self, operation, args, operation_id, authorized):
        selected = canonical_arguments(operation, args)
        notebook_id = selected["notebook_id"]
        section_id = selected.get("section_id")
        deadline = self._monotonic() + MAX_SECONDS
        grant, _ = self._checkpoint(selected, authorized, deadline)
        identity_before = self._identity(selected, grant, authorized, deadline)
        raw, notebook_before = self._get("notebook", selected, grant, authorized, deadline)
        notebook = _notebook(raw, notebook_id)
        result = {
            "notebook": _projection(notebook),
            "notebook_before_response": notebook_before,
            "pages_retrieved": False,
        }
        if section_id is not None:
            raw, before = self._get("section", selected, grant, authorized, deadline)
            section = _section(raw, notebook_id, section_id)
            result |= {"section": _projection(section), "section_before_response": before}
            if operation == PAGES_LIST:
                limit = selected["max_results"]
                raw, proof = self._get("pages", selected, grant, authorized, deadline, limit=limit)
                result |= _page(raw, notebook_id, section_id, limit) | {
                    "max_results": limit,
                    "pages_response": proof,
                    "pages_retrieved": True,
                }
            raw, after = self._get("section", selected, grant, authorized, deadline)
            if _section(raw, notebook_id, section_id) != section:
                raise ProviderError("onenote-section-changed")
            result["section_after_response"] = after
        raw, notebook_after = self._get("notebook", selected, grant, authorized, deadline)
        if _notebook(raw, notebook_id) != notebook:
            raise ProviderError("onenote-notebook-changed")
        identity_after = self._identity(selected, grant, authorized, deadline)
        self._checkpoint(selected, authorized, deadline, grant)
        result |= {
            "notebook_id": notebook_id,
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
            "metadata_retention": RETENTION,
            "identity_before": identity_before,
            "identity_after": identity_after,
            "notebook_after_response": notebook_after,
            "content_retrieved": False,
            "previews_retrieved": False,
            "links_retrieved": False,
            "resources_retrieved": False,
            "recipient_authorized": False,
            "auto_import": False,
        }
        if section_id is not None:
            result["section_id"] = section_id
        return Evidence(PROVIDER, operation, section_id or notebook_id, _utc(self._clock()), result)


def _proof(value):
    try:
        graph._check_source(value)
    except (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        raise ValueError() from None


def _check_identity(value, tenant):
    if type(value) is not dict or set(value) != {"me", "organization"}:
        raise ValueError()
    _proof(value["me"])
    if tenant == PERSONAL_TENANT:
        if value["organization"] is not None:
            raise ValueError()
    else:
        _proof(value["organization"])


def _check_label(value):
    if type(value) is not dict or set(value) != {"text", "characters", "truncated"}:
        raise ValueError()
    length = value["characters"]
    if (
        type(length) is not int
        or not 0 <= length <= MAX_NAME
        or type(value["truncated"]) is not bool
        or value["truncated"] != (length > PREVIEW)
        or type(value["text"]) is not str
        or len(value["text"]) != min(length, PREVIEW)
    ):
        raise ValueError()
    _text(value["text"], PREVIEW, empty=True)


def _check_metadata(value, notebook, section=None):
    expected = {"notebook_id", "name", "modified_at"} | (
        {"user_role", "is_shared"} if section is None else {"section_id"}
    )
    if type(value) is not dict or set(value) != expected or value["notebook_id"] != notebook:
        raise ValueError()
    if section is None:
        if value["user_role"] != "owner" or value["is_shared"] is not False:
            raise ValueError()
    elif value["section_id"] != section:
        raise ValueError()
    _check_label(value["name"])
    _timestamp(value["modified_at"])


def _receipt_counts(operation, args, data):
    selected = canonical_arguments(operation, args)
    notebook, section = selected["notebook_id"], selected.get("section_id")
    expected = {
        "notebook_id",
        "notebook",
        "notebook_before_response",
        "notebook_after_response",
        "pages_retrieved",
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
        "metadata_retention",
        "identity_before",
        "identity_after",
        "content_retrieved",
        "previews_retrieved",
        "links_retrieved",
        "resources_retrieved",
        "recipient_authorized",
        "auto_import",
    }
    if section is not None:
        expected |= {"section_id", "section", "section_before_response", "section_after_response"}
    if operation == PAGES_LIST:
        expected |= {
            "page_metadata",
            "page_count",
            "coverage",
            "complete",
            "partial_reason",
            "max_results",
            "pages_response",
        }
    if type(data) is not dict or set(data) - {"task_epoch"} != expected:
        raise ValueError()
    if "task_epoch" in data and (type(data["task_epoch"]) is not int or data["task_epoch"] < 0):
        raise ValueError()
    if (
        data["notebook_id"] != notebook
        or data.get("section_id") != section
        or type(data["account_id"]) is not str
        or not _ACCOUNT.fullmatch(data["account_id"])
        or principal_id(data["microsoft_subject"]) != data["microsoft_subject"]
        or principal_id(data["microsoft_tenant_id"]) != data["microsoft_tenant_id"]
        or data["tenant_verification"]
        != (
            "personal-tenant-attestation-and-me"
            if data["microsoft_tenant_id"] == PERSONAL_TENANT
            else "organization-id-bracketed"
        )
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
        or data["pages_retrieved"] is not (operation == PAGES_LIST)
        or any(
            data[key] is not False
            for key in (
                "content_retrieved",
                "previews_retrieved",
                "links_retrieved",
                "resources_retrieved",
                "recipient_authorized",
                "auto_import",
            )
        )
    ):
        raise ValueError()
    for key in ("identity_before", "identity_after"):
        _check_identity(data[key], data["microsoft_tenant_id"])
    for key in ("notebook_before_response", "notebook_after_response"):
        _proof(data[key])
    _check_metadata(data["notebook"], notebook)
    if section is not None:
        for key in ("section_before_response", "section_after_response"):
            _proof(data[key])
        _check_metadata(data["section"], notebook, section)
    if operation != PAGES_LIST:
        return None, False
    _proof(data["pages_response"])
    rows, coverage = data["page_metadata"], data["coverage"]
    if (
        type(data["max_results"]) is not int
        or data["max_results"] != selected["max_results"]
        or type(rows) is not list
        or len(rows) > selected["max_results"]
        or type(data["page_count"]) is not int
        or data["page_count"] != len(rows)
        or data["complete"] is not False
        or type(coverage) is not dict
        or type(coverage.get("continuation_reported")) is not bool
        or coverage != _coverage(coverage["continuation_reported"])
        or type(coverage.get("pages")) is not int
        or any(
            coverage.get(key) is not False
            for key in (
                "total_verified",
                "atomic_snapshot",
                "includes_content",
                "includes_previews",
                "includes_links",
            )
        )
        or data["partial_reason"]
        != ("additional-page-reported" if coverage["continuation_reported"] else "bounded-first-page-only")
    ):
        raise ValueError()
    ids = set()
    for row in rows:
        if (
            type(row) is not dict
            or set(row) != {"page_id", "notebook_id", "section_id", "title", "modified_at"}
            or row["notebook_id"] != notebook
            or row["section_id"] != section
            or opaque_id(row["page_id"]) in ids
        ):
            raise ValueError()
        ids.add(row["page_id"])
        _check_label(row["title"])
        _timestamp(row["modified_at"])
    return len(rows), coverage["continuation_reported"]


def _validated_evidence(operation, args, evidence):
    if type(evidence) is dict:
        if set(evidence) != {"provider", "operation", "external_id", "retrieved_at", "data", "verified"}:
            raise ValueError()
        evidence = Evidence(**evidence)
    selected = canonical_arguments(operation, args)
    if (
        type(evidence) is not Evidence
        or evidence.provider != PROVIDER
        or evidence.operation != operation
        or evidence.external_id != selected.get("section_id", selected["notebook_id"])
        or evidence.verified is not True
    ):
        raise ValueError()
    _timestamp(evidence.retrieved_at)
    count, continuation = _receipt_counts(operation, args, evidence.data)
    return evidence, count, continuation


def transient_display(operation, args, evidence):
    try:
        checked, _, _ = _validated_evidence(operation, args, evidence)
        data = checked.data
        display = {
            "metadata_retention": RETENTION,
            "notebook": {
                key: data["notebook"][key] for key in ("name", "modified_at", "user_role", "is_shared")
            },
            "pages_retrieved": data["pages_retrieved"],
        }
        if operation != NOTEBOOK_GET:
            display["section"] = {key: data["section"][key] for key in ("name", "modified_at")}
        if operation == PAGES_LIST:
            display |= {
                key: data[key]
                for key in ("page_count", "max_results", "coverage", "complete", "partial_reason")
            }
            display["page_metadata"] = [
                {key: row[key] for key in ("title", "modified_at")} for row in data["page_metadata"]
            ]
        return json.loads(json.dumps(display, ensure_ascii=True))
    except (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return None


def durable_audit_receipt(operation, args, evidence):
    try:
        checked, _, _ = _validated_evidence(operation, args, evidence)
        return {
            "provider": PROVIDER,
            "operation": operation,
            "verified": True,
            "retrieved_at": checked.retrieved_at,
            "provider_metadata_persisted": False,
        }
    except (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return None


def render_onenote_receipt(operation, args, evidence, *, profile="friend"):
    """Transient display only; host must not persist count-bearing reply."""
    try:
        _, count, continuation = _validated_evidence(operation, args, evidence)
        if operation == NOTEBOOK_GET:
            return "I checked that OneNote notebook's metadata."
        if operation == SECTION_GET:
            return "I checked that OneNote section's metadata."
        lead = "Retrieved" if profile == "robotic" else "I retrieved"
        return (
            f"{lead} metadata for {count} OneNote page"
            + ("" if count == 1 else "s")
            + " in the bounded first page. "
            + ("Microsoft reported further results." if continuation else "This is not a complete inventory.")
            + " No page contents were read."
        )
    except (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return None
