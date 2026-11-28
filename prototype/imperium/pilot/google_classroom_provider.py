"""Student-only exact Google Classroom metadata; response content is transient-only.

No grades, submissions, roster, materials or writes. Never persist the full Evidence
or count-bearing reply; use durable_audit_receipt only after current grant validation.
"""

from dataclasses import dataclass, field
from datetime import date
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

NAMESPACE = "google-classroom-read"
PROVIDER = "google-classroom"
IDENTITY_SCOPE = "openid"
COURSES_READ_SCOPE = "https://www.googleapis.com/auth/classroom.courses.readonly"
COURSEWORK_ME_READ_SCOPE = "https://www.googleapis.com/auth/classroom.coursework.me.readonly"
SCOPES = frozenset({IDENTITY_SCOPE, IDENTITY_EMAIL, COURSES_READ_SCOPE, COURSEWORK_ME_READ_SCOPE})
API = "https://classroom.googleapis.com/v1"
COURSE_GET = "classroom.course.get"
COURSEWORK_LIST = "classroom.coursework.list"
SOURCE = (
    "authenticated Google Classroom v1 student-only bounded read; exact independently admitted active course"
)
RETENTION = "transient-only"
MAX_COURSES = 20
MEMBERSHIP_LIMIT = 50
DEFAULT_RESULTS = 10
MAX_RESULTS = 25
MAX_RESPONSE = 262144
MAX_SECONDS = 45.0
MAX_COURSE_NAME = 750
MAX_WORK_TITLE = 3000
PREVIEW = 512
_ACCOUNT = common._ACCOUNT
_SUBJECT = common._SUBJECT
_TOKEN = common._TOKEN
_ID_PATTERN = r"[1-9][0-9]{0,63}"
_ID = re.compile(_ID_PATTERN + r"\Z", re.ASCII)
_ID_SCHEMA = _string(64, pattern="^" + _ID_PATTERN + "$")
_TIME = re.compile(r"[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{9})?Z\Z", re.ASCII)
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z", re.ASCII)
MEMBERSHIP_FIELDS = "courses(id),nextPageToken"
COURSE_FIELDS = "id,name,courseState,updateTime"
WORK_FIELDS = "courseWork(courseId,id,title,state,workType,dueDate,dueTime,updateTime),nextPageToken"
WORK_TYPES = frozenset({"ASSIGNMENT", "SHORT_ANSWER_QUESTION", "MULTIPLE_CHOICE_QUESTION"})
CAPABILITIES = {
    COURSE_GET: {
        "description": "Read metadata of one exact independently admitted active Google Classroom course with current student membership. No roster, grades, submissions or writes.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema({"course_id": _ID_SCHEMA}, ["course_id"]),
    },
    COURSEWORK_LIST: {
        "description": "Read one bounded first page of published coursework metadata visible to the signed-in student in an exact active admitted course. No submissions, grades, materials, descriptions, answers, roster, traversal or writes.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema(
            {
                "course_id": _ID_SCHEMA,
                "max_results": {"type": "integer", "minimum": 1, "maximum": MAX_RESULTS},
            },
            ["course_id"],
        ),
    },
}


@dataclass(frozen=True)
class GoogleClassroomGrant:
    namespace: str
    account_id: str
    subject: str
    revision: int
    account_epoch: int
    scopes: frozenset[str]
    course_ids: tuple[str, ...]
    access_token: str = field(repr=False)
    expires_at: float = 0.0


def _matches(value, pattern):
    return type(value) is str and pattern.fullmatch(value) is not None


def course_id(value, *, argument=False):
    if not _matches(value, _ID):
        raise ProviderError("invalid-arguments" if argument else "classroom-response-invalid")
    return value


def admitted_ids(rows):
    if (
        type(rows) is not tuple
        or not 1 <= len(rows) <= MAX_COURSES
        or any(not _matches(row, _ID) for row in rows)
        or len(set(rows)) != len(rows)
    ):
        raise ProviderError("classroom-admission-invalid")
    return frozenset(rows)


def canonical_arguments(operation, args):
    if type(operation) is not str or operation not in CAPABILITIES:
        raise ProviderError("unsupported-capability")
    _validate(args, CAPABILITIES[operation]["parameters"])
    result = {"course_id": course_id(args["course_id"], argument=True)}
    if operation == COURSEWORK_LIST:
        limit = args.get("max_results", DEFAULT_RESULTS)
        if type(limit) is not int or not 1 <= limit <= MAX_RESULTS:
            raise ProviderError("invalid-arguments")
        result["max_results"] = limit
    return result


def _utc(value):
    try:
        return common._utc(value)
    except ProviderError:
        raise ProviderError("classroom-response-invalid") from None


def _timestamp(value):
    try:
        return common._timestamp(value)
    except ProviderError:
        raise ProviderError("classroom-response-invalid") from None


def _literal(value, maximum, *, empty=False):
    try:
        return common._literal(value, maximum, empty=empty)
    except ProviderError:
        raise ProviderError("classroom-response-invalid") from None


def _preview(value, maximum):
    value = _literal(value, maximum)
    return {"text": value[:PREVIEW], "characters": len(value), "truncated": len(value) > PREVIEW}


def _identity(value, subject):
    if (
        type(value) is not dict
        or not {"sub", "email", "email_verified"} <= set(value)
        or set(value) - {"sub", "email", "email_verified", "hd"}
        or value["sub"] != subject
        or value["email_verified"] is not True
    ):
        raise ProviderError("classroom-identity-mismatch")
    _literal(value["email"], 512)
    if "hd" in value:
        _literal(value["hd"], 255)


def _continuation(value):
    token = value.get("nextPageToken", "")
    if type(token) is not str:
        raise ProviderError("classroom-response-invalid")
    _literal(token, 8192, empty=True)
    if token and not token.strip():
        raise ProviderError("classroom-response-invalid")
    return bool(token)


def _enrolled(value, selected):
    if type(value) is not dict or set(value) - {"courses", "nextPageToken"}:
        raise ProviderError("classroom-membership-invalid")
    rows = value.get("courses", [])
    if type(rows) is not list or len(rows) > MEMBERSHIP_LIMIT:
        raise ProviderError("classroom-membership-invalid")
    continuation = _continuation(value)
    ids = set()
    for row in rows:
        if type(row) is not dict or set(row) != {"id"}:
            raise ProviderError("classroom-membership-invalid")
        identifier = course_id(row["id"])
        if identifier in ids:
            raise ProviderError("classroom-membership-invalid")
        ids.add(identifier)
    if selected not in ids:
        raise ProviderError("classroom-student-membership-unverified")
    return {
        "student_membership_verified": True,
        "membership_first_page": True,
        "continuation_reported": continuation,
    }


def _course(value, selected):
    if (
        type(value) is not dict
        or set(value) != {"id", "name", "courseState", "updateTime"}
        or course_id(value["id"]) != selected
        or value["courseState"] != "ACTIVE"
    ):
        raise ProviderError("classroom-course-mismatch")
    return {
        "course_id": selected,
        "name": _literal(value["name"], MAX_COURSE_NAME),
        "state": "ACTIVE",
        "updated_at": _timestamp(value["updateTime"]),
    }


def _course_projection(value):
    return value | {"name": _preview(value["name"], MAX_COURSE_NAME)}


def _date(value):
    if (
        type(value) is not dict
        or set(value) != {"year", "month", "day"}
        or any(type(x) is not int for x in value.values())
    ):
        raise ProviderError("classroom-due-date-invalid")
    try:
        return date(value["year"], value["month"], value["day"]).isoformat()
    except (ValueError, OverflowError):
        raise ProviderError("classroom-due-date-invalid") from None


def _time(value):
    # Proto3 JSON may omit zero-valued components, including midnight.
    if type(value) is not dict or set(value) - {"hours", "minutes", "seconds", "nanos"}:
        raise ProviderError("classroom-due-time-invalid")
    hours, minutes, seconds, nanos = (value.get(key, 0) for key in ("hours", "minutes", "seconds", "nanos"))
    if any(type(x) is not int for x in (hours, minutes, seconds, nanos)) or not (
        0 <= hours <= 23 and 0 <= minutes <= 59 and 0 <= seconds <= 59 and 0 <= nanos <= 999999999
    ):
        raise ProviderError("classroom-due-time-invalid")
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}" + (f".{nanos:09d}" if nanos else "") + "Z"


def _work(value, selected):
    required = {"courseId", "id", "title", "state", "workType", "updateTime"}
    if (
        type(value) is not dict
        or not required <= set(value)
        or set(value) - (required | {"dueDate", "dueTime"})
        or course_id(value["courseId"]) != selected
        or value["state"] != "PUBLISHED"
        or type(value["workType"]) is not str
        or value["workType"] not in WORK_TYPES
        or "dueTime" in value
        and "dueDate" not in value
    ):
        raise ProviderError("classroom-coursework-mismatch")
    return {
        "coursework_id": course_id(value["id"]),
        "course_id": selected,
        "title": _preview(value["title"], MAX_WORK_TITLE),
        "state": "PUBLISHED",
        "work_type": value["workType"],
        "updated_at": _timestamp(value["updateTime"]),
        "due_date_utc": _date(value["dueDate"]) if "dueDate" in value else None,
        "due_time_utc": _time(value["dueTime"]) if "dueTime" in value else None,
    }


def _coverage(continuation):
    return {
        "scope": "visible-published-coursework-metadata-for-enrolled-student",
        "pages": 1,
        "continuation_reported": continuation,
        "order": "provider-returned",
        "requested_order": "updateTime desc",
        "atomic_snapshot": False,
        "includes_grades": False,
        "includes_submissions": False,
        "includes_roster": False,
        "includes_descriptions": False,
        "includes_materials": False,
        "includes_answers": False,
        "total_coursework_verified": False,
        "completion_status_verified": False,
    }


def _page(value, selected, limit):
    if type(value) is not dict or set(value) - {"courseWork", "nextPageToken"}:
        raise ProviderError("classroom-page-mismatch")
    rows = value.get("courseWork", [])
    if type(rows) is not list or len(rows) > limit:
        raise ProviderError("classroom-response-limit")
    continuation = _continuation(value)
    coursework = [_work(row, selected) for row in rows]
    if len({row["coursework_id"] for row in coursework}) != len(coursework):
        raise ProviderError("classroom-page-mismatch")
    return {
        "coursework": coursework,
        "coursework_count": len(coursework),
        "coverage": _coverage(continuation),
        "complete": False,
        "partial_reason": "additional-page-reported" if continuation else "bounded-metadata-only",
    }


class GoogleClassroomConnector:
    """Separate exact enrolled active course grant; fixed student-only GETs."""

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
            raise ProviderError("classroom-transient-host-required")
        if (
            not _matches(account_id, _ACCOUNT)
            or not _matches(subject, _SUBJECT)
            or type(revision) is not int
            or revision <= 0
            or type(account_epoch) is not int
            or account_epoch < 0
            or not all(callable(value) for value in (load_grant, clock, monotonic))
        ):
            raise ProviderError("classroom-connection-invalid")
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
            raise ProviderError("classroom-read-deadline")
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
            raise ProviderError("classroom-connection-unavailable") from None
        if (
            type(grant) is not GoogleClassroomGrant
            or grant.namespace != NAMESPACE
            or grant.account_id != self.account_id
            or grant.subject != self.subject
            or type(grant.revision) is not int
            or grant.revision != self.revision
            or type(grant.account_epoch) is not int
            or grant.account_epoch != self.account_epoch
            or (expected is not None and grant != expected)
        ):
            raise ProviderError("classroom-connection-changed")
        if type(grant.scopes) is not frozenset or grant.scopes != SCOPES:
            raise ProviderError("classroom-scope-missing-or-unapproved")
        if selected not in admitted_ids(grant.course_ids):
            raise ProviderError("classroom-course-not-admitted")
        if (
            type(grant.access_token) is not str
            or not 1 <= len(grant.access_token) <= 4096
            or not _TOKEN.fullmatch(grant.access_token)
        ):
            raise ProviderError("classroom-credential-invalid")
        now = self._clock()
        if (
            type(now) not in (int, float)
            or not math.isfinite(now)
            or type(grant.expires_at) not in (int, float)
            or not now < grant.expires_at <= 253402300799
            or not math.isfinite(grant.expires_at)
        ):
            raise ProviderError("classroom-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        return grant, self._remaining(deadline)

    def _get(self, kind, selected, grant, authorized, deadline, *, limit=None):
        _, remaining = self._checkpoint(selected, authorized, deadline, grant)
        segment = quote(course_id(selected, argument=True), safe="")
        if kind == "identity" and limit is None:
            url, params = USERINFO_URL, {}
        elif kind == "membership" and limit is None:
            url, params = (
                API + "/courses",
                {
                    "studentId": "me",
                    "courseStates": "ACTIVE",
                    "pageSize": str(MEMBERSHIP_LIMIT),
                    "fields": MEMBERSHIP_FIELDS,
                },
            )
        elif kind == "metadata" and limit is None:
            url, params = API + "/courses/" + segment, {"fields": COURSE_FIELDS}
        elif kind == "coursework" and type(limit) is int and 1 <= limit <= MAX_RESULTS:
            url, params = (
                API + "/courses/" + segment + "/courseWork",
                {
                    "courseWorkStates": "PUBLISHED",
                    "orderBy": "updateTime desc",
                    "pageSize": str(limit),
                    "fields": WORK_FIELDS,
                },
            )
        else:
            raise ProviderError("classroom-unsupported-read")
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
                        401: "classroom-reconnect-required",
                        403: "classroom-access-denied",
                        404: "classroom-course-not-found",
                        429: "classroom-rate-limited",
                    }.get(response.status_code, "classroom-http-error")
                    if type(response.status_code) is int
                    else "classroom-http-error"
                )
                raise ProviderError(code)
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("classroom-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self._checkpoint(selected, authorized, deadline, grant)
                if type(chunk) is not bytes:
                    raise ProviderError("classroom-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("classroom-response-limit")
                chunks.append(chunk)
            raw = b"".join(chunks)
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict or "error" in value:
                raise ProviderError("classroom-response-invalid")
        except requests.RequestException:
            raise ProviderError("classroom-network-error") from None
        except (ValueError, UnicodeError, RecursionError, TypeError, AttributeError, OverflowError):
            raise ProviderError("classroom-response-invalid") from None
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

    def _membership(self, selected, grant, authorized, deadline):
        value, proof = self._get("membership", selected, grant, authorized, deadline)
        return _enrolled(value, selected) | {"response": proof}

    def execute(self, operation, args, operation_id, authorized):
        parsed = canonical_arguments(operation, args)
        selected = parsed["course_id"]
        deadline = self._monotonic() + MAX_SECONDS
        grant, _ = self._checkpoint(selected, authorized, deadline)
        identity_before = self._identity(selected, grant, authorized, deadline)
        enrollment_before = self._membership(selected, grant, authorized, deadline)
        raw, before_proof = self._get("metadata", selected, grant, authorized, deadline)
        before = _course(raw, selected)
        result = {
            "course": _course_projection(before),
            "course_before_response": before_proof,
            "coursework_retrieved": False,
        }
        if operation == COURSEWORK_LIST:
            limit = parsed["max_results"]
            page_value, page_proof = self._get(
                "coursework", selected, grant, authorized, deadline, limit=limit
            )
            page = _page(page_value, selected, limit)
            raw_after, after_proof = self._get("metadata", selected, grant, authorized, deadline)
            after = _course(raw_after, selected)
            if after != before:
                raise ProviderError("classroom-course-changed")
            result |= page | {
                "max_results": limit,
                "page_response": page_proof,
                "course_after": _course_projection(after),
                "course_after_response": after_proof,
                "coursework_retrieved": True,
            }
        enrollment_after = self._membership(selected, grant, authorized, deadline)
        identity_after = self._identity(selected, grant, authorized, deadline)
        self._checkpoint(selected, authorized, deadline, grant)
        return Evidence(
            PROVIDER,
            operation,
            selected,
            _utc(self._clock()),
            result
            | {
                "course_id": selected,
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
                "enrollment_before": enrollment_before,
                "enrollment_after": enrollment_after,
                "metadata_retention": RETENTION,
                "grades_retrieved": False,
                "submissions_retrieved": False,
                "roster_retrieved": False,
                "descriptions_retrieved": False,
                "materials_retrieved": False,
                "answers_retrieved": False,
                "recipient_authorized": False,
                "auto_import": False,
            },
        )


def _proof(value):
    try:
        common._check_proof(value)
    except (ProviderError, ValueError, TypeError, KeyError, AttributeError):
        raise ValueError() from None


def _check_enrollment(value):
    if (
        type(value) is not dict
        or set(value)
        != {"student_membership_verified", "membership_first_page", "continuation_reported", "response"}
        or value["student_membership_verified"] is not True
        or value["membership_first_page"] is not True
        or type(value["continuation_reported"]) is not bool
    ):
        raise ValueError()
    _proof(value["response"])


def _check_label(value, maximum):
    if (
        type(value) is not dict
        or set(value) != {"text", "characters", "truncated"}
        or type(value["characters"]) is not int
        or not 1 <= value["characters"] <= maximum
        or type(value["truncated"]) is not bool
        or value["truncated"] != (value["characters"] > PREVIEW)
        or type(value["text"]) is not str
        or len(value["text"]) != min(value["characters"], PREVIEW)
    ):
        raise ValueError()
    _literal(value["text"], PREVIEW, empty=value["truncated"])


def _check_course(value, selected):
    if (
        type(value) is not dict
        or set(value) != {"course_id", "name", "state", "updated_at"}
        or value["course_id"] != selected
        or value["state"] != "ACTIVE"
    ):
        raise ValueError()
    _check_label(value["name"], MAX_COURSE_NAME)
    _timestamp(value["updated_at"])


def _check_work(value, selected):
    if (
        type(value) is not dict
        or set(value)
        != {
            "coursework_id",
            "course_id",
            "title",
            "state",
            "work_type",
            "updated_at",
            "due_date_utc",
            "due_time_utc",
        }
        or value["course_id"] != selected
        or value["state"] != "PUBLISHED"
        or type(value["work_type"]) is not str
        or value["work_type"] not in WORK_TYPES
    ):
        raise ValueError()
    course_id(value["coursework_id"])
    _check_label(value["title"], MAX_WORK_TITLE)
    _timestamp(value["updated_at"])
    day, clock = value["due_date_utc"], value["due_time_utc"]
    if day is not None:
        if not _matches(day, _DATE):
            raise ValueError()
        date.fromisoformat(day)
    if clock is not None:
        if day is None or not _matches(clock, _TIME):
            raise ValueError()
        hours, minutes, seconds = (int(clock[i : i + 2]) for i in (0, 3, 6))
        if not (0 <= hours <= 23 and 0 <= minutes <= 59 and 0 <= seconds <= 59) or (
            len(clock) > 9 and clock[9:18] == "000000000"
        ):
            raise ValueError()


def _receipt_counts(operation, args, data):
    parsed = canonical_arguments(operation, args)
    selected = parsed["course_id"]
    required = {
        "course_id",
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
        "enrollment_before",
        "enrollment_after",
        "course",
        "course_before_response",
        "coursework_retrieved",
        "grades_retrieved",
        "submissions_retrieved",
        "roster_retrieved",
        "descriptions_retrieved",
        "materials_retrieved",
        "answers_retrieved",
        "recipient_authorized",
        "auto_import",
    }
    if operation == COURSEWORK_LIST:
        required |= {
            "coursework",
            "coursework_count",
            "coverage",
            "complete",
            "partial_reason",
            "max_results",
            "course_after",
            "course_after_response",
            "page_response",
        }
    if (
        type(data) is not dict
        or not required <= set(data)
        or set(data) - (required | {"task_epoch"})
        or ("task_epoch" in data and (type(data["task_epoch"]) is not int or data["task_epoch"] < 0))
        or data["course_id"] != selected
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
        or data["coursework_retrieved"] is not (operation == COURSEWORK_LIST)
        or any(
            data[k] is not False
            for k in (
                "grades_retrieved",
                "submissions_retrieved",
                "roster_retrieved",
                "descriptions_retrieved",
                "materials_retrieved",
                "answers_retrieved",
                "recipient_authorized",
                "auto_import",
            )
        )
    ):
        raise ValueError()
    _proof(data["identity_before"])
    _proof(data["identity_after"])
    _proof(data["course_before_response"])
    _check_enrollment(data["enrollment_before"])
    _check_enrollment(data["enrollment_after"])
    _check_course(data["course"], selected)
    if operation == COURSE_GET:
        return 0, False
    _proof(data["page_response"])
    _proof(data["course_after_response"])
    _check_course(data["course_after"], selected)
    if data["course_after"] != data["course"]:
        raise ValueError()
    rows, coverage = data["coursework"], data["coverage"]
    if (
        type(data["max_results"]) is not int
        or data["max_results"] != parsed["max_results"]
        or type(rows) is not list
        or len(rows) > parsed["max_results"]
        or type(data["coursework_count"]) is not int
        or data["coursework_count"] != len(rows)
        or type(coverage) is not dict
        or type(coverage.get("continuation_reported")) is not bool
        or coverage != _coverage(coverage["continuation_reported"])
        or type(coverage.get("pages")) is not int
        or any(type(coverage.get(k)) is not bool for k, v in _coverage(False).items() if type(v) is bool)
        or data["complete"] is not False
        or data["partial_reason"]
        != ("additional-page-reported" if coverage["continuation_reported"] else "bounded-metadata-only")
    ):
        raise ValueError()
    for row in rows:
        _check_work(row, selected)
    if len({row["coursework_id"] for row in rows}) != len(rows):
        raise ValueError()
    return len(rows), coverage["continuation_reported"]


def _validated_evidence(operation, args, evidence):
    if type(evidence) is dict:
        if set(evidence) != {"provider", "operation", "external_id", "retrieved_at", "data", "verified"}:
            raise ValueError()
        evidence = Evidence(**evidence)
    if (
        type(evidence) is not Evidence
        or evidence.provider != PROVIDER
        or evidence.operation != operation
        or evidence.external_id != canonical_arguments(operation, args)["course_id"]
        or evidence.verified is not True
    ):
        raise ValueError()
    _timestamp(evidence.retrieved_at)
    count, continuation = _receipt_counts(operation, args, evidence.data)
    return evidence, count, continuation


def transient_display(operation, args, evidence):
    """Detached bounded literal owner view; no raw provider IDs or authority."""
    try:
        checked, _, _ = _validated_evidence(operation, args, evidence)
        data = checked.data
        display = {
            "metadata_retention": RETENTION,
            "course": {key: data["course"][key] for key in ("name", "state", "updated_at")},
            "coursework_retrieved": data["coursework_retrieved"],
        }
        if operation == COURSEWORK_LIST:
            display |= {
                key: data[key]
                for key in ("coursework_count", "max_results", "coverage", "complete", "partial_reason")
            }
            display["coursework"] = [
                {
                    key: row[key]
                    for key in ("title", "state", "work_type", "updated_at", "due_date_utc", "due_time_utc")
                }
                for row in data["coursework"]
            ]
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


def render_classroom_receipt(operation, args, evidence, *, profile="friend"):
    """Transient display only; the count-bearing reply must not enter durable history."""
    try:
        _, count, continuation = _validated_evidence(operation, args, evidence)
        if operation == COURSE_GET:
            return "I checked that active Classroom course's metadata."
        lead = "Retrieved" if profile == "robotic" else "I retrieved"
        return (
            f"{lead} metadata for {count} published Classroom coursework item"
            + ("" if count == 1 else "s")
            + " from the bounded first page. "
            + (
                "Classroom reported another page; this is a partial result."
                if continuation
                else "Classroom reported no additional page for this read."
            )
            + " This isn't a complete coursework inventory or a submission status check."
        )
    except (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return None
