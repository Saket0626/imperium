"""Exact admitted Google Forms title and publication metadata only.

No questions, responses, answers, Drive links or writes. Transient host only.
"""

from dataclasses import dataclass, field
from hashlib import sha256
import json
import math
import re
import time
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


from . import google_tasks_provider as common

NAMESPACE = "google-forms-read"
PROVIDER = "google-forms"
IDENTITY_SCOPE = "openid"
FORMS_READ_SCOPE = "https://www.googleapis.com/auth/forms.body.readonly"
SCOPES = frozenset({IDENTITY_SCOPE, IDENTITY_EMAIL, FORMS_READ_SCOPE})
API = "https://forms.googleapis.com/v1"
FORM_GET = "forms.form.get"
SOURCE = "authenticated Google Forms v1 exact independently admitted form metadata; access, not ownership or sharing authority"
RETENTION = "transient-only"
MAX_FORMS = 20
MAX_RESPONSE = 65536
MAX_SECONDS = 30.0
MAX_TITLE = 4096
PREVIEW = 512
_ACCOUNT = common._ACCOUNT
_SUBJECT = common._SUBJECT
_TOKEN = common._TOKEN
# Documented formId alphabet; local length bound, no URL or aliases.
_ID_PATTERN = r"[A-Za-z0-9_-]{1,256}"
_ID = re.compile(_ID_PATTERN + r"\Z", re.ASCII)
_ID_SCHEMA = _string(256, pattern="^" + _ID_PATTERN + "$")
FORM_FIELDS = (
    "formId,info(title,documentTitle),publishSettings(publishState(isPublished,isAcceptingResponses))"
)
CAPABILITIES = {
    FORM_GET: {
        "description": "Read title and explicitly returned publication/accepting-response metadata of one exact independently admitted Google Forms form. No question structure, responses, answer keys, sharing settings, links or writes.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema({"form_id": _ID_SCHEMA}, ["form_id"]),
    },
}


@dataclass(frozen=True)
class GoogleFormsGrant:
    namespace: str
    account_id: str
    subject: str
    revision: int
    account_epoch: int
    scopes: frozenset[str]
    form_ids: tuple[str, ...]
    access_token: str = field(repr=False)
    expires_at: float = 0.0


def _matches(value, pattern):
    return type(value) is str and pattern.fullmatch(value) is not None


def form_id(value, *, argument=False):
    if not _matches(value, _ID):
        raise ProviderError("invalid-arguments" if argument else "forms-response-invalid")
    return value


def admitted_ids(rows):
    if (
        type(rows) is not tuple
        or not 1 <= len(rows) <= MAX_FORMS
        or any(not _matches(row, _ID) for row in rows)
        or len(set(rows)) != len(rows)
    ):
        raise ProviderError("forms-admission-invalid")
    return frozenset(rows)


def canonical_arguments(operation, args):
    if type(operation) is not str or operation != FORM_GET:
        raise ProviderError("unsupported-capability")
    _validate(args, CAPABILITIES[operation]["parameters"])
    return {"form_id": form_id(args["form_id"], argument=True)}


def _utc(value):
    try:
        return common._utc(value)
    except ProviderError:
        raise ProviderError("forms-response-invalid") from None


def _timestamp(value):
    try:
        return common._timestamp(value)
    except ProviderError:
        raise ProviderError("forms-response-invalid") from None


def _literal(value, maximum, *, empty=False):
    try:
        return common._literal(value, maximum, empty=empty)
    except ProviderError:
        raise ProviderError("forms-response-invalid") from None


def _preview(value):
    if value is None:
        return None
    value = _literal(value, MAX_TITLE, empty=True)
    return {"text": value[:PREVIEW], "characters": len(value), "truncated": len(value) > PREVIEW}


def _identity(value, subject):
    if (
        type(value) is not dict
        or not {"sub", "email", "email_verified"} <= set(value)
        or set(value) - {"sub", "email", "email_verified", "hd"}
        or value["sub"] != subject
        or value["email_verified"] is not True
    ):
        raise ProviderError("forms-identity-mismatch")
    _literal(value["email"], 512)
    if "hd" in value:
        _literal(value["hd"], 255)


def _form(value, selected):
    if (
        type(value) is not dict
        or not {"formId", "info"} <= set(value)
        or set(value) - {"formId", "info", "publishSettings"}
        or form_id(value["formId"]) != selected
    ):
        raise ProviderError("forms-form-mismatch")
    info = value["info"]
    if type(info) is not dict or set(info) - {"title", "documentTitle"} or not info:
        raise ProviderError("forms-response-invalid")
    titles = {}
    for source, key in (("title", "title"), ("documentTitle", "document_title")):
        # Absence is unknown, not an invented default. Explicit empty strings
        # are valid, distinct from absent.
        titles[key] = _literal(info[source], MAX_TITLE, empty=True) if source in info else None
    published, accepting = None, None
    if "publishSettings" in value:
        settings = value["publishSettings"]
        if type(settings) is not dict or set(settings) - {"publishState"}:
            raise ProviderError("forms-response-invalid")
        if "publishState" in settings:
            state = settings["publishState"]
            if type(state) is not dict or set(state) - {"isPublished", "isAcceptingResponses"}:
                raise ProviderError("forms-response-invalid")
            if any(type(flag) is not bool for flag in state.values()):
                raise ProviderError("forms-response-invalid")
            published, accepting = state.get("isPublished"), state.get("isAcceptingResponses")
            if published is False and accepting is True:
                raise ProviderError("forms-publication-contradiction")
    return {"form_id": selected, **titles, "published": published, "accepting_responses": accepting}


def _form_projection(value):
    return value | {"title": _preview(value["title"]), "document_title": _preview(value["document_title"])}


class GoogleFormsConnector:
    """Separate exact admitted form grant; fixed metadata-only GETs."""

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
    ):
        # Existing generic durable Evidence paths must not accidentally use this
        # connector. Caller needs a verified transient-only host boundary.
        if transient_output is not True:
            raise ProviderError("forms-transient-host-required")
        if (
            not _matches(account_id, _ACCOUNT)
            or not _matches(subject, _SUBJECT)
            or type(revision) is not int
            or revision <= 0
            or type(account_epoch) is not int
            or account_epoch < 0
            or not all(callable(value) for value in (load_grant, clock, monotonic))
        ):
            raise ProviderError("forms-connection-invalid")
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
            raise ProviderError("forms-read-deadline")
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
            raise ProviderError("forms-connection-unavailable") from None
        if (
            type(grant) is not GoogleFormsGrant
            or grant.namespace != NAMESPACE
            or grant.account_id != self.account_id
            or grant.subject != self.subject
            or type(grant.revision) is not int
            or grant.revision != self.revision
            or type(grant.account_epoch) is not int
            or grant.account_epoch != self.account_epoch
            or (expected is not None and grant != expected)
        ):
            raise ProviderError("forms-connection-changed")
        if type(grant.scopes) is not frozenset or grant.scopes != SCOPES:
            raise ProviderError("forms-scope-missing-or-unapproved")
        if selected not in admitted_ids(grant.form_ids):
            raise ProviderError("forms-form-not-admitted")
        if (
            type(grant.access_token) is not str
            or not 1 <= len(grant.access_token) <= 4096
            or not _TOKEN.fullmatch(grant.access_token)
        ):
            raise ProviderError("forms-credential-invalid")
        now = self._clock()
        if (
            type(now) not in (int, float)
            or not math.isfinite(now)
            or type(grant.expires_at) not in (int, float)
            or not now < grant.expires_at <= 253402300799
            or not math.isfinite(grant.expires_at)
        ):
            raise ProviderError("forms-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        return grant, self._remaining(deadline)

    def _get(self, kind, selected, grant, authorized, deadline):
        _, remaining = self._checkpoint(selected, authorized, deadline, grant)
        segment = quote(form_id(selected, argument=True), safe="")
        if kind == "identity":
            url, params = USERINFO_URL, {}
        elif kind == "metadata":
            url, params = API + "/forms/" + segment, {"fields": FORM_FIELDS}
        else:
            raise ProviderError("forms-unsupported-read")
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
                        401: "forms-reconnect-required",
                        403: "forms-access-denied",
                        404: "forms-form-not-found",
                        429: "forms-rate-limited",
                    }.get(response.status_code, "forms-http-error")
                    if type(response.status_code) is int
                    else "forms-http-error"
                )
                raise ProviderError(code)
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("forms-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self._checkpoint(selected, authorized, deadline, grant)
                if type(chunk) is not bytes:
                    raise ProviderError("forms-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("forms-response-limit")
                chunks.append(chunk)
            raw = b"".join(chunks)
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict or "error" in value:
                raise ProviderError("forms-response-invalid")
        except requests.RequestException:
            raise ProviderError("forms-network-error") from None
        except (ValueError, UnicodeError, RecursionError, TypeError, AttributeError, OverflowError):
            raise ProviderError("forms-response-invalid") from None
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
        _identity(value, grant.subject)
        return proof

    def execute(self, operation, args, operation_id, authorized):
        selected = canonical_arguments(operation, args)["form_id"]
        deadline = self._monotonic() + MAX_SECONDS
        grant, _ = self._checkpoint(selected, authorized, deadline)
        identity_before = self._identity(selected, grant, authorized, deadline)
        raw, before_proof = self._get("metadata", selected, grant, authorized, deadline)
        before = _form(raw, selected)
        raw, after_proof = self._get("metadata", selected, grant, authorized, deadline)
        after = _form(raw, selected)
        if before != after:
            raise ProviderError("forms-form-changed")
        identity_after = self._identity(selected, grant, authorized, deadline)
        self._checkpoint(selected, authorized, deadline, grant)
        return Evidence(
            PROVIDER,
            operation,
            selected,
            _utc(self._clock()),
            {
                "form_id": selected,
                "form": _form_projection(before),
                "form_before_response": before_proof,
                "form_after_response": after_proof,
                "account_id": self.account_id,
                "google_subject": self.subject,
                "grant_namespace": NAMESPACE,
                "connection_revision": self.revision,
                "admission_epoch": self.account_epoch,
                "account_epoch": self.account_epoch,
                "untrusted_content": True,
                "source": SOURCE,
                "identity_before": identity_before,
                "identity_after": identity_after,
                "metadata_retention": RETENTION,
                "ownership_verified": False,
                "questions_retrieved": False,
                "responses_retrieved": False,
                "answers_retrieved": False,
                "sharing_retrieved": False,
                "links_retrieved": False,
                "recipient_authorized": False,
                "auto_import": False,
            },
        )


def _proof(value):
    try:
        common._check_proof(value)
    except (ProviderError, ValueError, TypeError, KeyError, AttributeError):
        raise ValueError() from None


def _check_label(value):
    if value is None:
        return
    if (
        type(value) is not dict
        or set(value) != {"text", "characters", "truncated"}
        or type(value["characters"]) is not int
        or not 0 <= value["characters"] <= MAX_TITLE
        or type(value["truncated"]) is not bool
        or value["truncated"] != (value["characters"] > PREVIEW)
        or type(value["text"]) is not str
        or len(value["text"]) != min(value["characters"], PREVIEW)
    ):
        raise ValueError()
    _literal(value["text"], PREVIEW, empty=True)


def _check_form(value, selected):
    if (
        type(value) is not dict
        or set(value) != {"form_id", "title", "document_title", "published", "accepting_responses"}
        or value["form_id"] != selected
        or value["title"] is None
        and value["document_title"] is None
        or any(
            value[key] is not None and type(value[key]) is not bool
            for key in ("published", "accepting_responses")
        )
        or value["published"] is False
        and value["accepting_responses"] is True
    ):
        raise ValueError()
    _check_label(value["title"])
    _check_label(value["document_title"])


def _receipt_counts(operation, args, data):
    selected = canonical_arguments(operation, args)["form_id"]
    required = {
        "form_id",
        "form",
        "account_id",
        "google_subject",
        "grant_namespace",
        "connection_revision",
        "admission_epoch",
        "account_epoch",
        "untrusted_content",
        "source",
        "metadata_retention",
        "identity_before",
        "identity_after",
        "form_before_response",
        "form_after_response",
        "ownership_verified",
        "questions_retrieved",
        "responses_retrieved",
        "answers_retrieved",
        "sharing_retrieved",
        "links_retrieved",
        "recipient_authorized",
        "auto_import",
    }
    if (
        type(data) is not dict
        or not required <= set(data)
        or set(data) - required - {"task_epoch"}
        or "task_epoch" in data
        and (type(data["task_epoch"]) is not int or data["task_epoch"] < 0)
        or data["form_id"] != selected
        or not _matches(data["account_id"], _ACCOUNT)
        or not _matches(data["google_subject"], _SUBJECT)
        or data["grant_namespace"] != NAMESPACE
        or type(data["connection_revision"]) is not int
        or data["connection_revision"] <= 0
        or type(data["admission_epoch"]) is not int
        or data["admission_epoch"] < 0
        or type(data["account_epoch"]) is not int
        or data["account_epoch"] != data["admission_epoch"]
        or data["untrusted_content"] is not True
        or data["source"] != SOURCE
        or data["metadata_retention"] != RETENTION
        or any(
            data[key] is not False
            for key in (
                "ownership_verified",
                "questions_retrieved",
                "responses_retrieved",
                "answers_retrieved",
                "sharing_retrieved",
                "links_retrieved",
                "recipient_authorized",
                "auto_import",
            )
        )
    ):
        raise ValueError()
    for key in ("identity_before", "identity_after", "form_before_response", "form_after_response"):
        _proof(data[key])
    _check_form(data["form"], selected)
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
        or evidence.external_id != canonical_arguments(operation, args)["form_id"]
        or evidence.verified is not True
    ):
        raise ValueError()
    _timestamp(evidence.retrieved_at)
    _receipt_counts(operation, args, evidence.data)
    return evidence, 0, False


def transient_display(operation, args, evidence):
    """Detached owner-only metadata; no raw provider IDs, hashes or authority."""
    try:
        checked, _, _ = _validated_evidence(operation, args, evidence)
        form = checked.data["form"]
        display = {
            "metadata_retention": RETENTION,
            "form": {
                key: form[key] for key in ("title", "document_title", "published", "accepting_responses")
            },
            "ownership_verified": False,
            "responses_retrieved": False,
        }
        return json.loads(json.dumps(display, ensure_ascii=True))
    except (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return None


def durable_audit_receipt(operation, args, evidence):
    """Closed audit-only projection; no provider-derived literal or count persists.

    Host must validate current grant/revision before invoking. This is not Evidence
    and cannot be passed back to the execution/receipt path. It records host
    dispatch/verification only; not the underlying provider data.
    """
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


def render_forms_receipt(operation, args, evidence, *, profile="friend"):
    """Generic confirmation; private metadata belongs in transient owner view."""
    try:
        _validated_evidence(operation, args, evidence)
        return "I checked that form's metadata. No questions or responses were retrieved."
    except (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return None
