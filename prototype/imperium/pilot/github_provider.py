"""Bounded GitHub repository, issue and pull-request reads.

Only a host-admitted, expiring fine-grained PAT grant for exact repository
names and stable numeric IDs can authorize these GETs. Provider text is inert
activity data, not model instructions. No discovery, code/content traversal,
write, download, redirects, OAuth, token refresh or public-access fallback.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
import re
import time
import unicodedata
from urllib.parse import urlsplit

import requests

from .contracts import Evidence, ProviderError
from .google import _schema, _string, _validate, _unique_json_object, _reject_json_constant


PROVIDER = "github"
NAMESPACE = "github-read"
API = "https://api.github.com"
API_VERSION = "2026-03-10"
USER_URL = API + "/user"
REPOSITORY_GET = "github.repository.get"
ISSUE_GET = "github.issue.get"
PULL_GET = "github.pull.get"
METADATA_READ = "metadata:read"
ISSUES_READ = "issues:read"
PULL_REQUESTS_READ = "pull_requests:read"
# These are VANCE's attested fine-grained permission labels, not OAuth scopes.
SCOPES = frozenset({METADATA_READ, ISSUES_READ, PULL_REQUESTS_READ})
MAX_REPOSITORIES = 20
MAX_RESPONSE = 524288
MAX_TEXT = 16000
MAX_DESCRIPTION = 2048
MAX_NUMBER = 2**31 - 1
MAX_ID = 2**63 - 1
MAX_SECONDS = 45.0
_ACCOUNT = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")
_SUBJECT = re.compile(r"[1-9][0-9]{0,18}\Z")
_OWNER = r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}"
_REPO = r"[A-Za-z0-9._-]{1,100}"
_REPOSITORY = re.compile(rf"{_OWNER}/{_REPO}\Z")
_TOKEN = re.compile(r"github_pat_[A-Za-z0-9_]{8,1024}\Z")
# Optional correlation only. Retain a compact colon-delimited hex ID, never
# arbitrary header text (which might accidentally contain a secret).
_REQUEST_ID = re.compile(r"[0-9A-Fa-f]{1,24}(?::[0-9A-Fa-f]{1,24}){2,4}\Z")
_HASH = re.compile(r"[a-f0-9]{64}\Z")

_REPO_ARG = _string(165, pattern=rf"^{_OWNER}/{_REPO}$")
_NUMBER_ARG = {"type": "integer", "minimum": 1, "maximum": MAX_NUMBER}

CAPABILITIES = {
    REPOSITORY_GET: {
        "description": "Read metadata for one exact previously admitted GitHub OWNER/REPO, not files or code.",
        "mutation": False,
        "scopes": [METADATA_READ],
        "parameters": _schema({"repository": _REPO_ARG}, ["repository"]),
    },
    ISSUE_GET: {
        "description": "Read the bounded title, status and body of one exact GitHub issue by admitted OWNER/REPO and issue number; not comments or pull requests.",
        "mutation": False,
        "scopes": [METADATA_READ, ISSUES_READ],
        "parameters": _schema({"repository": _REPO_ARG, "number": _NUMBER_ARG}, ["repository", "number"]),
    },
    PULL_GET: {
        "description": "Read one exact GitHub pull request by admitted OWNER/REPO and pull request number, including state, draft/merged status, title and bounded body; not files, diff, commits or reviews.",
        "mutation": False,
        "scopes": [METADATA_READ, PULL_REQUESTS_READ],
        "parameters": _schema({"repository": _REPO_ARG, "number": _NUMBER_ARG}, ["repository", "number"]),
    },
}


def repository_name(value, *, argument=False):
    code = "invalid-arguments" if argument else "github-response-invalid"
    if type(value) is not str or not _REPOSITORY.fullmatch(value):
        raise ProviderError(code)
    owner, repo = value.split("/")
    if repo in {".", ".."} or repo.casefold().endswith(".git"):
        raise ProviderError(code)
    return owner.lower() + "/" + repo.lower()


def _id(value):
    if type(value) is not int or not 1 <= value <= MAX_ID:
        raise ProviderError("github-response-invalid")
    return value


def _subject(value):
    return type(value) is str and bool(_SUBJECT.fullmatch(value)) and int(value) <= MAX_ID


def _number(value, *, argument=False):
    if type(value) is not int or not 1 <= value <= MAX_NUMBER:
        raise ProviderError("invalid-arguments" if argument else "github-response-invalid")
    return value


def _text(value, limit, *, empty=False, body=False):
    if type(value) is not str or len(value) > limit or (not empty and not value.strip()):
        raise ProviderError("github-response-invalid")
    try:
        value.encode("utf-8")
    except UnicodeError:
        raise ProviderError("github-response-invalid") from None
    # Preserve normal multilingual shaping and joined emoji. Other controls
    # (including bidirectional overrides) are outside this inert projection.
    if any(
        unicodedata.category(char).startswith("C")
        and char not in "\u200c\u200d"
        and not (body and char in "\n\r\t")
        for char in value
    ):
        raise ProviderError("github-response-invalid")
    return value


def _timestamp(value):
    value = _text(value, 80)
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError()
    except (ValueError, OverflowError):
        raise ProviderError("github-response-invalid") from None
    return value


def _optional_timestamp(value):
    return None if value is None else _timestamp(value)


def _utc(now):
    try:
        return datetime.fromtimestamp(now, timezone.utc).isoformat()
    except (ValueError, OverflowError, TypeError, OSError):
        raise ProviderError("github-clock-unavailable") from None


def _boolean(value):
    if type(value) is not bool:
        raise ProviderError("github-response-invalid")
    return value


def _state(value):
    if type(value) is not str or value not in {"open", "closed"}:
        raise ProviderError("github-response-invalid")
    return value


def _body(value, limit=MAX_TEXT):
    if value is None:
        return {"text": "", "present": False, "characters": 0, "truncated": False}
    text = _text(value, MAX_RESPONSE, empty=True, body=True)
    return {"text": text[:limit], "present": True, "characters": len(text), "truncated": len(text) > limit}


@dataclass(frozen=True)
class RepositoryBinding:
    """Host-pinned canonical name and stable GitHub numeric repository ID."""

    full_name: str
    repository_id: int


def _bindings(value):
    if type(value) is not tuple or not 1 <= len(value) <= MAX_REPOSITORIES:
        raise ProviderError("github-repositories-invalid")
    names, ids = set(), set()
    for binding in value:
        if (
            type(binding) is not RepositoryBinding
            or repository_name(binding.full_name) != binding.full_name
            or _id(binding.repository_id) in ids
            or binding.full_name in names
        ):
            raise ProviderError("github-repositories-invalid")
        names.add(binding.full_name)
        ids.add(binding.repository_id)
    return {binding.full_name: binding.repository_id for binding in value}


@dataclass(frozen=True)
class GitHubGrant:
    namespace: str
    account_id: str
    subject: str  # Stable numeric GitHub user ID, not the mutable login.
    revision: int
    account_epoch: int  # Provider admission epoch, NOT the shared task epoch.
    scopes: frozenset[str]
    repositories: tuple[RepositoryBinding, ...]
    access_token: str = field(repr=False)
    expires_at: float


def _repository_match(value, selected, repository_id):
    if type(value) is not dict:
        raise ProviderError("github-response-invalid")
    if repository_name(value.get("full_name")) != selected or _id(value.get("id")) != repository_id:
        raise ProviderError("github-result-mismatch")


def _repo_metadata(value, selected, repository_id):
    _repository_match(value, selected, repository_id)
    owner = value.get("owner")
    name = value.get("name")
    if type(owner) is not dict or type(owner.get("login")) is not str or type(name) is not str:
        raise ProviderError("github-response-invalid")
    if repository_name(owner["login"] + "/" + name) != selected:
        raise ProviderError("github-result-mismatch")
    return {
        "repository": selected,
        "repository_id": repository_id,
        "private": _boolean(value.get("private")),
        "archived": _boolean(value.get("archived")),
        "default_branch": _text(value.get("default_branch"), 256),
        "description": _body(value.get("description"), MAX_DESCRIPTION),
    }


def _api_path(value, path):
    if type(value) is not str or len(value) > 512:
        raise ProviderError("github-response-invalid")
    try:
        parsed = urlsplit(value)
        if (
            not value.isascii()
            or parsed.scheme != "https"
            or parsed.netloc != "api.github.com"
            or parsed.query
            or parsed.fragment
            or parsed.path.casefold() != path
            or value.casefold() != API + path
        ):
            raise ProviderError("github-result-mismatch")
    except ValueError:
        raise ProviderError("github-response-invalid") from None


def _item(value, selected, repository_id, number, *, pull):
    if type(value) is not dict or _number(value.get("number")) != number:
        raise ProviderError("github-result-mismatch")
    root = "/repos/" + selected
    endpoint = root + ("/pulls/" if pull else "/issues/") + str(number)
    _api_path(value.get("url"), endpoint)
    result = {
        "repository": selected,
        "repository_id": repository_id,
        "number": number,
        "item_id": _id(value.get("id")),
        "state": _state(value.get("state")),
        "title": _text(value.get("title"), 512),
        "body": _body(value.get("body")),
        "updated_at": _timestamp(value.get("updated_at")),
    }
    if pull:
        base = value.get("base")
        if type(base) is not dict:
            raise ProviderError("github-response-invalid")
        _repository_match(base.get("repo"), selected, repository_id)
        merged = _boolean(value.get("merged"))
        merged_at = _optional_timestamp(value.get("merged_at"))
        if merged != (merged_at is not None) or (merged and result["state"] != "closed"):
            raise ProviderError("github-response-invalid")
        result.update(
            base_ref=_text(base.get("ref"), 256),
            draft=_boolean(value.get("draft")),
            merged=merged,
            merged_at=merged_at,
        )
    else:
        _api_path(value.get("repository_url"), root)
        if "pull_request" in value:
            raise ProviderError("github-item-is-pull-request")
    return result


class GitHubReadConnector:
    """Fixed HTTPS destinations, exact read-grant admission and item validation."""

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
            or not _subject(subject)
            or type(revision) is not int
            or revision <= 0
            or type(account_epoch) is not int
            or account_epoch < 0
            or not all(callable(item) for item in (load_grant, clock, monotonic))
        ):
            raise ProviderError("github-connection-invalid")
        self.account_id, self.subject, self.revision, self.account_epoch = (
            account_id,
            subject,
            revision,
            account_epoch,
        )
        self._load_grant, self._clock, self._monotonic = load_grant, clock, monotonic
        self._session = requests.Session() if session is None else session
        self._owns_session = session is None
        if isinstance(self._session, requests.Session):
            self._session.trust_env = False
            self._session.auth = None
            self._session.verify = True
            self._session.cert = None
            self._session.proxies.clear()
        self._closed = False

    def close(self):
        self._closed = True
        if self._owns_session:
            self._session.close()

    def _remaining(self, deadline):
        remaining = deadline - self._monotonic()
        if not math.isfinite(remaining) or remaining <= 0:
            raise ProviderError("github-read-deadline")
        return remaining

    def _checkpoint(self, scopes, authorized, deadline, expected=None):
        def allowed():
            try:
                return not self._closed and authorized() is True
            except Exception:
                return False

        self._remaining(deadline)
        if not allowed():
            raise ProviderError("permission-revoked")
        try:
            grant = self._load_grant(self.account_id)
        except Exception:
            raise ProviderError("github-connection-unavailable") from None
        if (
            type(grant) is not GitHubGrant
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
            raise ProviderError("github-connection-changed")
        if type(grant.scopes) is not frozenset or not grant.scopes <= SCOPES or not scopes <= grant.scopes:
            raise ProviderError("github-scope-missing-or-unapproved")
        _bindings(grant.repositories)
        if type(grant.access_token) is not str or not _TOKEN.fullmatch(grant.access_token):
            raise ProviderError("github-credential-invalid")
        now = self._clock()
        if (
            type(now) not in (int, float)
            or not math.isfinite(now)
            or type(grant.expires_at) not in (int, float)
            or not math.isfinite(grant.expires_at)
            or grant.expires_at <= now
        ):
            raise ProviderError("github-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        return grant, self._remaining(deadline)

    def _get(self, url, grant, scopes, authorized, deadline):
        _, remaining = self._checkpoint(scopes, authorized, deadline, grant)
        response = None
        try:
            if isinstance(self._session, requests.Session):
                self._session.cookies.clear()
            response = self._session.request(
                "GET",
                url,
                headers={
                    "Authorization": "Bearer " + grant.access_token,
                    "Accept": "application/vnd.github+json",
                    "X-GitHub-Api-Version": API_VERSION,
                    "User-Agent": "VANCE-readonly/0.1",
                    "Accept-Encoding": "identity",
                },
                timeout=(min(5.0, remaining), min(12.0, remaining)),
                allow_redirects=False,
                stream=True,
            )
            status = response.status_code
            if type(status) is not int or status != 200:
                limited = (
                    status == 429
                    or status == 403
                    and (
                        response.headers.get("X-RateLimit-Remaining") == "0"
                        or bool(response.headers.get("Retry-After"))
                    )
                )
                code = (
                    "github-rate-limited"
                    if limited
                    else {
                        401: "github-reconnect-required",
                        403: "github-access-denied",
                        404: "github-resource-unavailable",
                        410: "github-resource-unavailable",
                    }.get(status, "github-http-error")
                )
                raise ProviderError(code, retryable=limited or type(status) is int and 500 <= status <= 599)
            if response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() not in {
                "application/json",
                "application/vnd.github+json",
            } or response.headers.get("Content-Encoding") not in (None, "identity"):
                raise ProviderError("github-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self._remaining(deadline)
                if type(chunk) is not bytes:
                    raise ProviderError("github-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("github-response-limit")
                chunks.append(chunk)
            raw = b"".join(chunks)
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict:
                raise ProviderError("github-response-invalid")
            request_id = response.headers.get("X-GitHub-Request-Id")
            provenance = {"sha256": sha256(raw).hexdigest(), "retrieved_at": _utc(self._clock())}
            if type(request_id) is str and _REQUEST_ID.fullmatch(request_id):
                provenance["request_id"] = request_id
        except requests.RequestException:
            raise ProviderError("github-network-error", retryable=True) from None
        except (ValueError, UnicodeError, RecursionError, TypeError, AttributeError, OverflowError):
            raise ProviderError("github-response-invalid") from None
        finally:
            if response is not None:
                try:
                    response.close()
                except Exception:
                    raise ProviderError("github-network-error", retryable=True) from None
        self._checkpoint(scopes, authorized, deadline, grant)
        return value, provenance

    def _identity(self, grant, scopes, authorized, deadline):
        result, _ = self._get(USER_URL, grant, scopes, authorized, deadline)
        if str(_id(result.get("id"))) != grant.subject or result.get("type") != "User":
            raise ProviderError("github-identity-mismatch")

    def execute(self, operation, args, operation_id, authorized):
        if type(operation) is not str or operation not in CAPABILITIES:
            raise ProviderError("unsupported-capability")
        _validate(args, CAPABILITIES[operation]["parameters"])
        selected = repository_name(args["repository"], argument=True)
        number = None if operation == REPOSITORY_GET else _number(args["number"], argument=True)
        scopes = frozenset(CAPABILITIES[operation]["scopes"])
        deadline = self._monotonic() + MAX_SECONDS
        grant, _ = self._checkpoint(scopes, authorized, deadline)
        repository_id = _bindings(grant.repositories).get(selected)
        if repository_id is None:
            raise ProviderError("github-repository-not-admitted")
        self._identity(grant, scopes, authorized, deadline)
        url = API + "/repos/" + selected
        value, before = self._get(url, grant, scopes, authorized, deadline)
        if operation == REPOSITORY_GET:
            metadata = _repo_metadata(value, selected, repository_id)
            result = metadata | {"response": before}
            external_id = str(repository_id)
        else:
            _repository_match(value, selected, repository_id)
            pull = operation == PULL_GET
            endpoint = url + ("/pulls/" if pull else "/issues/") + str(number)
            value, provenance = self._get(endpoint, grant, scopes, authorized, deadline)
            result = _item(value, selected, repository_id, number, pull=pull)
            check, after = self._get(url, grant, scopes, authorized, deadline)
            _repository_match(check, selected, repository_id)
            result.update(response=provenance, repository_before=before, repository_after=after)
            external_id = str(result["item_id"])
        self._identity(grant, scopes, authorized, deadline)
        self._checkpoint(scopes, authorized, deadline, grant)
        return Evidence(
            PROVIDER,
            operation,
            external_id,
            _utc(self._clock()),
            result
            | {
                "account_id": self.account_id,
                "github_subject": self.subject,
                "connection_revision": self.revision,
                "admission_epoch": self.account_epoch,
                "account_epoch": self.account_epoch,
                "grant_namespace": NAMESPACE,
                "untrusted_content": True,
                "source": "authenticated GitHub REST GET; independently admitted read grant",
            },
        )


def _validate_projection(value, limit):
    if type(value) is not dict or set(value) != {"text", "present", "characters", "truncated"}:
        raise ValueError()
    text = _text(value["text"], limit, empty=True, body=True)
    present, truncated, chars = value["present"], value["truncated"], value["characters"]
    if (
        type(present) is not bool
        or type(truncated) is not bool
        or type(chars) is not int
        or not 0 <= chars <= MAX_RESPONSE
        or len(text) != min(chars, limit)
        or truncated != (chars > limit)
        or (not present and chars != 0)
    ):
        raise ValueError()


def _check_response(value):
    if type(value) is not dict or set(value) not in (
        {"sha256", "retrieved_at"},
        {"sha256", "retrieved_at", "request_id"},
    ):
        raise ValueError()
    if not _HASH.fullmatch(_text(value["sha256"], 64)):
        raise ValueError()
    _timestamp(value["retrieved_at"])
    if "request_id" in value and not _REQUEST_ID.fullmatch(_text(value["request_id"], 120)):
        raise ValueError()


def render_github_receipt(operation, args, evidence, *, profile="friend"):
    """Pure deterministic presentation: never speak/prompt raw title or body."""
    try:
        if type(evidence) is dict:
            evidence = Evidence(**evidence)
        if (
            not isinstance(evidence, Evidence)
            or evidence.provider != PROVIDER
            or evidence.operation != operation
            or evidence.verified is not True
            or operation not in CAPABILITIES
            or type(evidence.data) is not dict
        ):
            return None
        _validate(args, CAPABILITIES[operation]["parameters"])
        selected = repository_name(args["repository"], argument=True)
        data = evidence.data
        _timestamp(evidence.retrieved_at)
        if (
            data.get("repository") != selected
            or data.get("grant_namespace") != NAMESPACE
            or data.get("untrusted_content") is not True
            or not _ACCOUNT.fullmatch(data["account_id"])
            or not _subject(data.get("github_subject"))
            or type(data.get("connection_revision")) is not int
            or data["connection_revision"] <= 0
            or type(data.get("admission_epoch")) is not int
            or data["admission_epoch"] < 0
            or type(data.get("account_epoch")) is not int
            or data["account_epoch"] != data["admission_epoch"]
        ):
            return None
        repository_id = _id(data["repository_id"])
        _check_response(data["response"])
        lead = "Retrieved" if profile == "robotic" else "I found"
        if operation == REPOSITORY_GET:
            if evidence.external_id != str(repository_id):
                return None
            _boolean(data["private"])
            _boolean(data["archived"])
            _text(data["default_branch"], 256)
            _validate_projection(data["description"], MAX_DESCRIPTION)
            status = "archived" if data["archived"] else "not archived"
            return f"{lead} repository metadata for {selected}. It is {status}. The details are in activity."
        number = _number(args["number"], argument=True)
        if _number(data["number"]) != number or evidence.external_id != str(_id(data["item_id"])):
            return None
        state = _state(data["state"])
        _timestamp(data["updated_at"])
        _text(data["title"], 512)
        _validate_projection(data["body"], MAX_TEXT)
        _check_response(data["repository_before"])
        _check_response(data["repository_after"])
        kind = "pull request" if operation == PULL_GET else "issue"
        if operation == PULL_GET:
            _text(data["base_ref"], 256)
            draft, merged = _boolean(data["draft"]), _boolean(data["merged"])
            merged_at = _optional_timestamp(data["merged_at"])
            if merged != (merged_at is not None) or (merged and state != "closed"):
                return None
            state = "merged" if merged else "open draft" if draft and state == "open" else state
        shortened = " The body was shortened to the read limit." if data["body"]["truncated"] else ""
        tail = (
            "The title and body are in activity."
            if data["body"]["present"]
            else "The title is in activity; GitHub returned no body."
        )
        return f"{lead} {kind} #{number} in {selected}. It is {state}.{shortened} {tail}"
    except (
        ProviderError,
        KeyError,
        ValueError,
        TypeError,
        AttributeError,
        UnicodeError,
        RecursionError,
        OverflowError,
    ):
        return None
