"""Independent Microsoft Graph delegated basic calendar metadata, exact bounded window.
No event body, attendees/organizer, links, joins, recurrence expansion or availability inference.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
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

NAMESPACE = "outlook-calendar-read"
PROVIDER = "outlook-calendar"
API = "https://graph.microsoft.com/v1.0"
CALENDAR_GET = "outlook-calendar.calendar.get"
EVENTS_LIST = "outlook-calendar.events.list"
USER_READ = "User.Read"
CALENDAR_READ_BASIC = "Calendars.ReadBasic"
SCOPES = frozenset({USER_READ, CALENDAR_READ_BASIC})
PERSONAL_TENANT = graph.PERSONAL_TENANT
SOURCE = (
    "authenticated Microsoft Graph v1.0 delegated basic-calendar GET; independently admitted exact calendar"
)
MAX_CALENDARS = 20
MAX_RESULTS = 50
DEFAULT_RESULTS = 20
MAX_DAYS = 31
MAX_RESPONSE = 262144
MAX_SECONDS = 45.0
MAX_ID = graph.MAX_ID
MAX_TOKEN = graph.MAX_TOKEN
MAX_SUBJECT = 4096
SUBJECT_PREVIEW = 512
_ACCOUNT = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")
_TOKEN = graph._TOKEN
_GUID = graph._GUID
_ALIASES = frozenset({"calendar", "calendars", "default", "primary", "me", "mycalendar", "calendarview"})
CALENDAR_FIELDS = "id,name,isDefaultCalendar,isSharedWithMe"
EVENT_FIELDS = "id,subject,start,end,isAllDay,isCancelled,showAs,type,sensitivity"
UTC_PREFERENCE = 'outlook.timezone="UTC"'
_CALENDAR_KEYS = frozenset(CALENDAR_FIELDS.split(","))
_EVENT_KEYS = frozenset(EVENT_FIELDS.split(","))
_ANNOTATIONS = frozenset({"@odata.context", "@odata.id", "@odata.type", "@odata.etag"})
_ID_SCHEMA = _string(MAX_ID, pattern=r"^[A-Za-z0-9_+/-]{1,510}={0,2}$")
_WINDOW_PATTERN = r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:Z|[+-][0-9]{2}:[0-9]{2})"
_WINDOW = re.compile(_WINDOW_PATTERN + r"\Z", re.ASCII)
_UTC_EVENT = re.compile(
    r"([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2})(?:\.([0-9]{1,7}))?(?:Z|\+00:00)?\Z", re.ASCII
)
_SHOW_AS = frozenset({"free", "tentative", "busy", "oof", "workingElsewhere", "unknown"})
_EVENT_TYPES = frozenset({"singleInstance", "occurrence", "exception"})
_SENSITIVITY = frozenset({"normal", "personal", "private", "confidential"})
_WINDOW_SCHEMA = _string(25, pattern="^" + _WINDOW_PATTERN + "$")
CAPABILITIES = {
    CALENDAR_GET: {
        "description": "Read metadata of one exact admitted Outlook Calendar calendar ID, not an alias/shared calendar or events.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema({"calendar_id": _ID_SCHEMA}, ["calendar_id"]),
    },
    EVENTS_LIST: {
        "description": "Read one bounded first page of basic Outlook Calendar event metadata for an exact admitted calendar and explicitly offset start/end (maximum 31 days). No body, attendees, joins, availability inference or writes.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema(
            {
                "calendar_id": _ID_SCHEMA,
                "start_at": _WINDOW_SCHEMA,
                "end_at": _WINDOW_SCHEMA,
                "max_results": {"type": "integer", "minimum": 1, "maximum": MAX_RESULTS},
            },
            ["calendar_id", "start_at", "end_at"],
        ),
    },
}


def principal_id(value):
    # Reuse the existing Graph canonical GUID parser, not To Do grant authority.
    try:
        return graph.principal_id(value)
    except ProviderError:
        raise ProviderError("outlook-calendar-identity-invalid") from None


def opaque_id(value, *, argument=False):
    try:
        return graph.list_id(value, argument=argument)
    except ProviderError:
        raise ProviderError(
            "invalid-arguments" if argument else "outlook-calendar-response-invalid"
        ) from None


def calendar_id(value, *, argument=False):
    selected = opaque_id(value, argument=argument)
    if selected.casefold() in _ALIASES:
        raise ProviderError("invalid-arguments" if argument else "outlook-calendar-resource-mismatch")
    return selected


def admitted_calendars(rows):
    if type(rows) is not tuple or not 1 <= len(rows) <= MAX_CALENDARS:
        raise ProviderError("outlook-calendar-admission-invalid")
    try:
        selected = {calendar_id(row, argument=True) for row in rows}
    except ProviderError:
        raise ProviderError("outlook-calendar-admission-invalid") from None
    if len(selected) != len(rows):
        raise ProviderError("outlook-calendar-admission-invalid")
    return frozenset(selected)


@dataclass(frozen=True)
class OutlookCalendarGrant:
    namespace: str
    account_id: str
    subject: str
    tenant_id: str
    revision: int
    account_epoch: int
    scopes: frozenset[str]
    calendar_ids: tuple[str, ...]
    access_token: str = field(repr=False)
    expires_at: float


def _window_time(value):
    if type(value) is not str or not _WINDOW.fullmatch(value):
        raise ProviderError("invalid-arguments")
    if value.endswith("-00:00"):
        raise ProviderError("invalid-arguments")
    if not value.endswith("Z"):
        hours, minutes = int(value[-5:-3]), int(value[-2:])
        if hours > 14 or minutes > 59 or (hours == 14 and minutes):
            raise ProviderError("invalid-arguments")
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)
    except (ValueError, OverflowError):
        raise ProviderError("invalid-arguments") from None


def canonical_arguments(operation, args):
    if type(operation) is not str or operation not in CAPABILITIES:
        raise ProviderError("unsupported-capability")
    _validate(args, CAPABILITIES[operation]["parameters"])
    result = {"calendar_id": calendar_id(args["calendar_id"], argument=True)}
    if operation == EVENTS_LIST:
        start, end = _window_time(args["start_at"]), _window_time(args["end_at"])
        limit = args.get("max_results", DEFAULT_RESULTS)
        if (
            not start < end
            or end - start > timedelta(days=MAX_DAYS)
            or type(limit) is not int
            or not 1 <= limit <= MAX_RESULTS
        ):
            raise ProviderError("invalid-arguments")
        result |= {"start_at": args["start_at"], "end_at": args["end_at"], "max_results": limit}
    return result


def _calendar(value, selected):
    if (
        type(value) is not dict
        or not _CALENDAR_KEYS <= set(value)
        or set(value) - (_CALENDAR_KEYS | _ANNOTATIONS)
        or value.get("@odata.type", "#microsoft.graph.calendar") != "#microsoft.graph.calendar"
        or calendar_id(value["id"]) != selected
        or value["isSharedWithMe"] is not False
        or type(value["isDefaultCalendar"]) is not bool
    ):
        raise ProviderError("outlook-calendar-resource-mismatch")
    _annotation(value)
    return {
        "calendar_id": selected,
        "name": _text(value["name"], 256),
        "is_default": value["isDefaultCalendar"],
        "is_shared_with_me": False,
    }


def _enum(value, allowed):
    if type(value) is not str or value not in allowed:
        raise ProviderError("outlook-calendar-event-mismatch")
    return value


def _zone(value):
    if type(value) is not dict or set(value) != {"dateTime", "timeZone"} or value["timeZone"] != "UTC":
        raise ProviderError("outlook-calendar-event-time-invalid")
    _instant(value["dateTime"])
    return {"date_time": value["dateTime"], "time_zone": "UTC"}


def _instant(value):
    if type(value) is not str or (match := _UTC_EVENT.fullmatch(value)) is None:
        raise ProviderError("outlook-calendar-event-time-invalid")
    try:
        base = datetime.fromisoformat(match[1]).replace(tzinfo=timezone.utc)
        # Exact Graph fractional seconds (up to 100ns), never round to microseconds.
        fraction = int((match[2] or "").ljust(7, "0"))
        return base, fraction
    except (ValueError, OverflowError):
        raise ProviderError("outlook-calendar-event-time-invalid") from None


def _overlap(start, end, args):
    left, right = _instant(start), _instant(end)
    lo, hi = (_window_time(args["start_at"]), 0), (_window_time(args["end_at"]), 0)
    # Half-open overlap; zero-duration point inside window is meaningful.
    if (
        right < left
        or (left == right and not lo <= left < hi)
        or (left != right and not (left < hi and right > lo))
    ):
        raise ProviderError("outlook-calendar-event-outside-window")


def _subject(value):
    if value is None:
        return None
    text = _text(value, MAX_SUBJECT, empty=True)
    return {"text": text[:SUBJECT_PREVIEW], "characters": len(text), "truncated": len(text) > SUBJECT_PREVIEW}


def _event(value, args):
    if (
        type(value) is not dict
        or not _EVENT_KEYS <= set(value)
        or set(value) - (_EVENT_KEYS | {"@odata.type", "@odata.etag"})
        or value.get("@odata.type", "#microsoft.graph.event") != "#microsoft.graph.event"
        or type(value["isAllDay"]) is not bool
        or type(value["isCancelled"]) is not bool
    ):
        raise ProviderError("outlook-calendar-event-mismatch")
    _annotation(value)
    start, end = _zone(value["start"]), _zone(value["end"])
    _overlap(start["date_time"], end["date_time"], args)
    sensitivity = _enum(value["sensitivity"], _SENSITIVITY)
    subject = _subject(value["subject"])
    return {
        "event_id": opaque_id(value["id"]),
        "subject": subject if sensitivity == "normal" else None,
        "subject_redacted": sensitivity != "normal",
        "start": start,
        "end": end,
        "is_all_day": value["isAllDay"],
        "is_cancelled": value["isCancelled"],
        "show_as": _enum(value["showAs"], _SHOW_AS),
        "event_type": _enum(value["type"], _EVENT_TYPES),
        "sensitivity": sensitivity,
    }


def _coverage(continuation):
    return {
        "scope": "calendar-view-basic-event-metadata-in-exact-window",
        "pages": 1,
        "order": "provider-returned",
        "continuation_reported": continuation,
        "atomic_snapshot": False,
        "includes_bodies": False,
        "includes_attendees": False,
        "includes_joins": False,
        "recurrence_expanded_locally": False,
        "availability_verified": False,
        "response_time_zone": "UTC",
        "all_day_local_dates_inferred": False,
    }


def _page(value, args):
    if (
        type(value) is not dict
        or "value" not in value
        or set(value) - {"value", "@odata.context", "@odata.nextLink"}
    ):
        raise ProviderError("outlook-calendar-page-mismatch")
    _annotation(value)
    rows = value["value"]
    if type(rows) is not list or len(rows) > args["max_results"]:
        raise ProviderError("outlook-calendar-response-limit")
    events = [_event(row, args) for row in rows]
    if len({row["event_id"] for row in events}) != len(events):
        raise ProviderError("outlook-calendar-page-mismatch")
    continuation = "@odata.nextLink" in value
    if continuation:
        # Never follow, parse, store or retry a provider continuation.
        _text(value["@odata.nextLink"], 8192)
    return {
        "events": events,
        "event_count": len(events),
        "coverage": _coverage(continuation),
        "complete": False,
        "partial_reason": "additional-page-reported" if continuation else "bounded-metadata-only",
    }


def _text(value, limit, *, empty=False):
    try:
        return graph._text(value, limit, empty=empty)
    except ProviderError:
        raise ProviderError("outlook-calendar-response-invalid") from None


def _timestamp(value):
    try:
        return graph._timestamp(value)
    except ProviderError:
        raise ProviderError("outlook-calendar-response-invalid") from None


def _utc(now):
    try:
        if type(now) not in (int, float) or not math.isfinite(now):
            raise ProviderError("outlook-calendar-clock-unavailable")
        return graph._utc(now)
    except ProviderError:
        raise ProviderError("outlook-calendar-clock-unavailable") from None


def _annotation(value):
    if "@odata.context" in value:
        _text(value["@odata.context"], 4096)
    if "@odata.id" in value:
        _text(value["@odata.id"], 4096)
    if "@odata.etag" in value:
        _text(value["@odata.etag"], 512)


class OutlookCalendarConnector:
    """Fixed Graph delegated reads with one exact calendar and a separate admission."""

    def __init__(
        self,
        account_id,
        subject,
        tenant_id,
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
            or principal_id(subject) != subject
            or principal_id(tenant_id) != tenant_id
            or type(revision) is not int
            or revision <= 0
            or type(account_epoch) is not int
            or account_epoch < 0
            or not all(callable(value) for value in (load_grant, clock, monotonic))
        ):
            raise ProviderError("outlook-calendar-connection-invalid")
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
            raise ProviderError("outlook-calendar-read-deadline")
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
            raise ProviderError("outlook-calendar-connection-unavailable") from None
        if (
            type(grant) is not OutlookCalendarGrant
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
            raise ProviderError("outlook-calendar-connection-changed")
        if type(grant.scopes) is not frozenset or grant.scopes != SCOPES:
            raise ProviderError("outlook-calendar-scope-missing-or-unapproved")
        if selected not in admitted_calendars(grant.calendar_ids):
            raise ProviderError("outlook-calendar-not-admitted")
        if (
            type(grant.access_token) is not str
            or not 8 <= len(grant.access_token) <= MAX_TOKEN
            or not _TOKEN.fullmatch(grant.access_token)
        ):
            raise ProviderError("outlook-calendar-credential-invalid")
        now = self._clock()
        if (
            type(now) not in (int, float)
            or not math.isfinite(now)
            or type(grant.expires_at) not in (int, float)
            or not now < grant.expires_at <= 253402300799
            or not math.isfinite(grant.expires_at)
        ):
            raise ProviderError("outlook-calendar-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        return grant, self._remaining(deadline)

    def _get(self, kind, selected, grant, authorized, deadline, *, event_args=None):
        _, remaining = self._checkpoint(selected, authorized, deadline, grant)
        segment = quote(calendar_id(selected, argument=True), safe="")
        if kind == "me" and event_args is None:
            url, params = API + "/me", {"$select": "id"}
        elif kind == "organization" and event_args is None and grant.tenant_id != PERSONAL_TENANT:
            url, params = API + "/organization", {"$select": "id"}
        elif kind == "calendar" and event_args is None:
            url, params = API + "/me/calendars/" + segment, {"$select": CALENDAR_FIELDS}
        elif kind == "events":
            selected_args = canonical_arguments(EVENTS_LIST, event_args)
            if selected_args["calendar_id"] != selected:
                raise ProviderError("outlook-calendar-unsupported-read")
            url, params = (
                API + "/me/calendars/" + segment + "/calendarView",
                {
                    "$select": EVENT_FIELDS,
                    "$top": str(selected_args["max_results"]),
                    "startDateTime": selected_args["start_at"],
                    "endDateTime": selected_args["end_at"],
                },
            )
        else:
            raise ProviderError("outlook-calendar-unsupported-read")
        headers = {
            "Authorization": "Bearer " + grant.access_token,
            "Accept": "application/json",
            "Accept-Encoding": "identity",
        }
        if kind == "events":
            headers["Prefer"] = UTC_PREFERENCE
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
                        401: "outlook-calendar-reconnect-required",
                        403: "outlook-calendar-access-denied",
                        404: "outlook-calendar-resource-unavailable",
                        410: "outlook-calendar-resource-unavailable",
                        429: "outlook-calendar-rate-limited",
                    }.get(status, "outlook-calendar-http-error")
                    if type(status) is int
                    else "outlook-calendar-http-error"
                )
                raise ProviderError(code)
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("outlook-calendar-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self._checkpoint(selected, authorized, deadline, grant)
                if type(chunk) is not bytes:
                    raise ProviderError("outlook-calendar-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("outlook-calendar-response-limit")
                chunks.append(chunk)
            raw = b"".join(chunks)
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict:
                raise ProviderError("outlook-calendar-response-invalid")
            proof = {"sha256": sha256(raw).hexdigest(), "retrieved_at": _utc(self._clock())}
            request_id = response.headers.get("request-id")
            if (
                type(request_id) is str
                and _GUID.fullmatch(request_id)
                and request_id.replace("-", "") != "0" * 32
            ):
                proof["request_id"] = request_id.lower()
        except requests.RequestException:
            raise ProviderError("outlook-calendar-network-error") from None
        except (ValueError, TypeError, AttributeError, UnicodeError, RecursionError, OverflowError):
            raise ProviderError("outlook-calendar-response-invalid") from None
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
            raise ProviderError("outlook-calendar-identity-mismatch")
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
                raise ProviderError("outlook-calendar-tenant-mismatch")
            _annotation(value)
        return {"me": me, "organization": organization}

    def execute(self, operation, args, operation_id, authorized):
        selected_args = canonical_arguments(operation, args)
        selected = selected_args["calendar_id"]
        deadline = self._monotonic() + MAX_SECONDS
        grant, _ = self._checkpoint(selected, authorized, deadline)
        identity_before = self._identity(selected, grant, authorized, deadline)
        before_value, before_proof = self._get("calendar", selected, grant, authorized, deadline)
        calendar = _calendar(before_value, selected)
        result = {
            "calendar": calendar,
            "calendar_before_response": before_proof,
            "calendar_fields": CALENDAR_FIELDS,
            "event_metadata_retrieved": False,
        }
        if operation == EVENTS_LIST:
            value, page_proof = self._get(
                "events", selected, grant, authorized, deadline, event_args=selected_args
            )
            page = _page(value, selected_args)
            after_value, after_proof = self._get("calendar", selected, grant, authorized, deadline)
            after = _calendar(after_value, selected)
            if after != calendar:
                raise ProviderError("outlook-calendar-resource-changed")
            result |= page | {
                "start_at": selected_args["start_at"],
                "end_at": selected_args["end_at"],
                "max_results": selected_args["max_results"],
                "page_response": page_proof,
                "calendar_after": after,
                "calendar_after_response": after_proof,
                "event_fields": EVENT_FIELDS,
                "event_metadata_retrieved": True,
            }
        identity_after = self._identity(selected, grant, authorized, deadline)
        self._checkpoint(selected, authorized, deadline, grant)
        return Evidence(
            PROVIDER,
            operation,
            selected,
            _utc(self._clock()),
            result
            | {
                "calendar_id": selected,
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
                "bodies_retrieved": False,
                "attendees_retrieved": False,
                "joins_retrieved": False,
                "availability_verified": False,
                "recipient_authorized": False,
                "auto_import": False,
            },
        )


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


def _check_subject(value):
    if value is None:
        return
    if (
        type(value) is not dict
        or set(value) != {"text", "characters", "truncated"}
        or type(value["characters"]) is not int
        or not 0 <= value["characters"] <= MAX_SUBJECT
        or type(value["truncated"]) is not bool
        or value["truncated"] != (value["characters"] > SUBJECT_PREVIEW)
        or type(value["text"]) is not str
        or len(value["text"]) != min(value["characters"], SUBJECT_PREVIEW)
    ):
        raise ValueError()
    _text(value["text"], SUBJECT_PREVIEW, empty=True)


def _check_calendar(value, selected):
    if (
        type(value) is not dict
        or set(value) != {"calendar_id", "name", "is_default", "is_shared_with_me"}
        or value["calendar_id"] != selected
        or value["is_shared_with_me"] is not False
        or type(value["is_default"]) is not bool
    ):
        raise ValueError()
    _text(value["name"], 256)


def _check_event(value, args):
    if (
        type(value) is not dict
        or set(value)
        != {
            "event_id",
            "subject",
            "subject_redacted",
            "start",
            "end",
            "is_all_day",
            "is_cancelled",
            "show_as",
            "event_type",
            "sensitivity",
        }
        or type(value["is_all_day"]) is not bool
        or type(value["is_cancelled"]) is not bool
    ):
        raise ValueError()
    sensitivity = _enum(value["sensitivity"], _SENSITIVITY)
    if value["subject_redacted"] is not (sensitivity != "normal") or (
        sensitivity != "normal" and value["subject"] is not None
    ):
        raise ValueError()
    _check_subject(value["subject"])
    for key in ("start", "end"):
        part = value[key]
        if type(part) is not dict or set(part) != {"date_time", "time_zone"} or part["time_zone"] != "UTC":
            raise ValueError()
    _overlap(value["start"]["date_time"], value["end"]["date_time"], args)
    _enum(value["show_as"], _SHOW_AS)
    _enum(value["event_type"], _EVENT_TYPES)
    return opaque_id(value["event_id"])


def _receipt_counts(operation, args, data):
    selected = canonical_arguments(operation, args)
    required = {
        "calendar_id",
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
        "calendar",
        "calendar_before_response",
        "calendar_fields",
        "event_metadata_retrieved",
        "bodies_retrieved",
        "attendees_retrieved",
        "joins_retrieved",
        "availability_verified",
        "recipient_authorized",
        "auto_import",
    }
    if operation == EVENTS_LIST:
        required |= {
            "events",
            "event_count",
            "coverage",
            "complete",
            "partial_reason",
            "start_at",
            "end_at",
            "max_results",
            "page_response",
            "calendar_after",
            "calendar_after_response",
            "event_fields",
        }
    if (
        type(data) is not dict
        or not required <= set(data)
        or set(data) - (required | {"task_epoch"})
        or ("task_epoch" in data and (type(data["task_epoch"]) is not int or data["task_epoch"] < 0))
        or data["calendar_id"] != selected["calendar_id"]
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
        or data["untrusted_content"] is not True
        or data["calendar_fields"] != CALENDAR_FIELDS
        or data["event_metadata_retrieved"] is not (operation == EVENTS_LIST)
        or any(
            data[key] is not False
            for key in (
                "bodies_retrieved",
                "attendees_retrieved",
                "joins_retrieved",
                "availability_verified",
                "recipient_authorized",
                "auto_import",
            )
        )
    ):
        raise ValueError()
    _check_identity(data["identity_before"], data["microsoft_tenant_id"])
    _check_identity(data["identity_after"], data["microsoft_tenant_id"])
    _proof(data["calendar_before_response"])
    _check_calendar(data["calendar"], selected["calendar_id"])
    if operation == CALENDAR_GET:
        return 0, False
    _proof(data["page_response"])
    _proof(data["calendar_after_response"])
    _check_calendar(data["calendar_after"], selected["calendar_id"])
    coverage, rows = data["coverage"], data["events"]
    if (
        data["calendar_after"] != data["calendar"]
        or data["event_fields"] != EVENT_FIELDS
        or data["start_at"] != selected["start_at"]
        or data["end_at"] != selected["end_at"]
        or type(data["max_results"]) is not int
        or data["max_results"] != selected["max_results"]
        or type(rows) is not list
        or len(rows) > selected["max_results"]
        or type(data["event_count"]) is not int
        or data["event_count"] != len(rows)
        or type(coverage) is not dict
        or type(coverage.get("continuation_reported")) is not bool
        or coverage != _coverage(coverage["continuation_reported"])
        or type(coverage.get("pages")) is not int
        or any(
            type(coverage.get(key)) is not bool for key, val in _coverage(False).items() if type(val) is bool
        )
        or data["complete"] is not False
        or data["partial_reason"]
        != ("additional-page-reported" if coverage["continuation_reported"] else "bounded-metadata-only")
    ):
        raise ValueError()
    ids = [_check_event(row, selected) for row in rows]
    if len(set(ids)) != len(ids):
        raise ValueError()
    return len(rows), coverage["continuation_reported"]


def render_outlook_calendar_receipt(operation, args, evidence, *, profile="friend"):
    try:
        if type(evidence) is dict:
            if set(evidence) != {"provider", "operation", "external_id", "retrieved_at", "data", "verified"}:
                return None
            evidence = Evidence(**evidence)
        selected = canonical_arguments(operation, args)["calendar_id"]
        if (
            type(evidence) is not Evidence
            or evidence.provider != PROVIDER
            or evidence.operation != operation
            or evidence.external_id != selected
            or evidence.verified is not True
        ):
            return None
        _timestamp(evidence.retrieved_at)
        count, continuation = _receipt_counts(operation, args, evidence.data)
        if operation == CALENDAR_GET:
            return "I checked that Outlook Calendar’s metadata. It reported no shared-with-me flag. Details are in activity."
        lead = "Retrieved" if profile == "robotic" else "I retrieved"
        reply = (
            f"{lead} basic metadata for {count} Outlook Calendar event"
            + ("" if count == 1 else "s")
            + " from the bounded first page."
        )
        reply += (
            " Microsoft reported another page; this is a partial result."
            if continuation
            else " Microsoft reported no additional page for this read."
        )
        return reply + " This does not establish availability. Details are in activity."
    except (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return None
