"""Trello non-Power-Up delegated read-only metadata, exact transient admission."""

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
from . import microsoft_todo_provider as common


NAMESPACE = "trello-read"
PROVIDER = "trello"
API = "https://api.trello.com/1"
BOARD_GET = "trello.board.get"
CARD_GET = "trello.card.get"
SCOPES = frozenset({"read:member:trello", "read:board:trello"})
SOURCE = "authenticated Trello REST v1 non-Power-Up delegated metadata GET; independently admitted exact workspace/board/card/list pins"
RETENTION = "transient-only"
MAX_TARGETS = 20
MAX_RESPONSE = 262144
MAX_SECONDS = 45.0
MAX_TOKEN = 8192
MAX_ACCESS_SECONDS = 3600
MAX_NAME = 4096
PREVIEW = 512
_ACCOUNT = re.compile(r"[A-Za-z0-9_-]{1,128}\Z", re.ASCII)
_ID_PATTERN = r"[0-9a-f]{24}"
_ID = re.compile(_ID_PATTERN + r"\Z", re.ASCII)
_TOKEN = common._TOKEN
_GUID = common._GUID
IDENTITY_FIELDS = "id"
BOARD_FIELDS = "id,name,closed,idOrganization,enterpriseOwned"
CARD_FIELDS = "id,name,closed,due,dueComplete,dateLastActivity,idBoard,idList,cardRole,mirrorSourceId"
_ID_SCHEMA = _string(24, pattern="^" + _ID_PATTERN + "$")
CAPABILITIES = {
    BOARD_GET: {
        "description": "Read metadata of one exact admitted Trello board in an exact non-enterprise workspace. No cards, members, descriptions or writes.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema({"board_id": _ID_SCHEMA}, ["board_id"]),
    },
    CARD_GET: {
        "description": "Read metadata of one exact separately admitted regular Trello card in its exact board/list. No body, comments, links, attachments, mirror source or writes.",
        "mutation": False,
        "scopes": sorted(SCOPES),
        "parameters": _schema({"board_id": _ID_SCHEMA, "card_id": _ID_SCHEMA}, ["board_id", "card_id"]),
    },
}


def trello_id(value, *, argument=False):
    if type(value) is not str or not _ID.fullmatch(value):
        raise ProviderError("invalid-arguments" if argument else "trello-id-invalid")
    return value


@dataclass(frozen=True)
class CardBinding:
    board_id: str
    card_id: str
    list_id: str


def admitted_targets(boards, cards):
    if (
        type(boards) is not tuple
        or not 1 <= len(boards) <= MAX_TARGETS
        or type(cards) is not tuple
        or len(cards) > MAX_TARGETS
    ):
        raise ProviderError("trello-admission-invalid")
    selected = {trello_id(row) for row in boards}
    if len(selected) != len(boards):
        raise ProviderError("trello-admission-invalid")
    bindings = {}
    for row in cards:
        if type(row) is not CardBinding:
            raise ProviderError("trello-admission-invalid")
        board, card, _lst = trello_id(row.board_id), trello_id(row.card_id), trello_id(row.list_id)
        if board not in selected or card in bindings:
            raise ProviderError("trello-admission-invalid")
        bindings[card] = row
    return selected, bindings


@dataclass(frozen=True)
class TrelloGrant:
    namespace: str
    account_id: str
    subject: str
    workspace_id: str
    revision: int
    account_epoch: int
    scopes: frozenset[str]
    boards: tuple[str, ...]
    cards: tuple[CardBinding, ...]
    access_token: str = field(repr=False)
    expires_at: float = 0.0


def canonical_arguments(operation, args):
    if type(operation) is not str or operation not in CAPABILITIES:
        raise ProviderError("unsupported-capability")
    _validate(args, CAPABILITIES[operation]["parameters"])
    result = {"board_id": trello_id(args["board_id"], argument=True)}
    if operation == CARD_GET:
        result["card_id"] = trello_id(args["card_id"], argument=True)
    return result


def _admitted(grant, selected):
    boards, cards = admitted_targets(grant.boards, grant.cards)
    return selected["board_id"] in boards and (
        "card_id" not in selected
        or selected["card_id"] in cards
        and cards[selected["card_id"]].board_id == selected["board_id"]
    )


def _text(value, limit, *, empty=False):
    try:
        return common._text(value, limit, empty=empty)
    except ProviderError:
        raise ProviderError("trello-response-invalid") from None


def _timestamp(value):
    try:
        value = common._timestamp(value)
        if not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,9})?(?:Z|\+00:00)",
            value,
            re.ASCII,
        ):
            raise ValueError()
        return value
    except (ProviderError, ValueError):
        raise ProviderError("trello-response-invalid") from None


def _utc(now):
    try:
        return common._utc(now)
    except ProviderError:
        raise ProviderError("trello-clock-unavailable") from None


def _label(value):
    value = _text(value, MAX_NAME, empty=True)
    return {"text": value[:PREVIEW], "characters": len(value), "truncated": len(value) > PREVIEW}


def _board(value, board, workspace):
    if type(value) is not dict or set(value) != {"id", "name", "closed", "idOrganization", "enterpriseOwned"}:
        raise ProviderError("trello-response-invalid")
    if (
        trello_id(value["id"]) != board
        or trello_id(value["idOrganization"]) != workspace
        or value["enterpriseOwned"] is not False
        or type(value["closed"]) is not bool
    ):
        raise ProviderError("trello-board-workspace-mismatch")
    return {
        "board_id": board,
        "workspace_id": workspace,
        "name": _text(value["name"], MAX_NAME, empty=True),
        "closed": value["closed"],
        "enterprise_owned": False,
    }


def _card(value, binding):
    if type(value) is not dict or set(value) != {
        "id",
        "name",
        "closed",
        "due",
        "dueComplete",
        "dateLastActivity",
        "idBoard",
        "idList",
        "cardRole",
        "mirrorSourceId",
    }:
        raise ProviderError("trello-response-invalid")
    if (
        trello_id(value["id"]) != binding.card_id
        or trello_id(value["idBoard"]) != binding.board_id
        or trello_id(value["idList"]) != binding.list_id
    ):
        raise ProviderError("trello-card-membership-mismatch")
    # Never follow or disclose a mirror/link/board/separator card. Require explicit
    # role and mirror-source null, not an omitted field from a partial response.
    if value["cardRole"] is not None or value["mirrorSourceId"] is not None:
        raise ProviderError("trello-card-type-unapproved")
    if type(value["closed"]) is not bool or type(value["dueComplete"]) is not bool:
        raise ProviderError("trello-response-invalid")
    return {
        "board_id": binding.board_id,
        "card_id": binding.card_id,
        "list_id": binding.list_id,
        "name": _text(value["name"], MAX_NAME, empty=True),
        "closed": value["closed"],
        "due_at": None if value["due"] is None else _timestamp(value["due"]),
        "due_complete": value["dueComplete"],
        "last_activity_at": _timestamp(value["dateLastActivity"]),
        "card_type": "regular",
    }


def _projection(value):
    return value | {"name": _label(value["name"])}


class TrelloConnector:
    """Fixed Graph reads, explicitly retained only in a transient host."""

    def __init__(
        self,
        account_id,
        subject,
        workspace_id,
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
            raise ProviderError("trello-transient-host-required")
        if (
            type(account_id) is not str
            or not _ACCOUNT.fullmatch(account_id)
            or trello_id(subject) != subject
            or trello_id(workspace_id) != workspace_id
            or type(revision) is not int
            or revision <= 0
            or type(account_epoch) is not int
            or account_epoch < 0
            or not all(callable(value) for value in (load_grant, clock, monotonic))
        ):
            raise ProviderError("trello-connection-invalid")
        self.account_id, self.subject, self.workspace_id = account_id, subject, workspace_id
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
            raise ProviderError("trello-read-deadline")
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
            raise ProviderError("trello-connection-unavailable") from None
        if (
            type(grant) is not TrelloGrant
            or grant.namespace != NAMESPACE
            or grant.account_id != self.account_id
            or grant.subject != self.subject
            or grant.workspace_id != self.workspace_id
            or type(grant.revision) is not int
            or grant.revision != self.revision
            or type(grant.account_epoch) is not int
            or grant.account_epoch != self.account_epoch
            or (expected is not None and grant != expected)
        ):
            raise ProviderError("trello-connection-changed")
        if type(grant.scopes) is not frozenset or grant.scopes != SCOPES:
            raise ProviderError("trello-scope-missing-or-unapproved")
        if not _admitted(grant, selected):
            raise ProviderError("trello-target-not-admitted")
        if (
            type(grant.access_token) is not str
            or not 8 <= len(grant.access_token) <= MAX_TOKEN
            or not _TOKEN.fullmatch(grant.access_token)
        ):
            raise ProviderError("trello-credential-invalid")
        now = self._clock()
        if (
            type(now) not in (int, float)
            or not math.isfinite(now)
            or type(grant.expires_at) not in (int, float)
            or not now < grant.expires_at <= now + MAX_ACCESS_SECONDS
            or not math.isfinite(grant.expires_at)
        ):
            raise ProviderError("trello-reconnect-required")
        if not allowed():
            raise ProviderError("permission-revoked")
        return grant, self._remaining(deadline)

    def _get(self, kind, selected, grant, authorized, deadline, *, limit=None):
        _, remaining = self._checkpoint(selected, authorized, deadline, grant)
        if kind == "identity" and limit is None:
            url, params = API + "/members/me", {"fields": IDENTITY_FIELDS}
        elif kind == "board" and limit is None:
            url, params = API + "/boards/" + quote(selected["board_id"], safe=""), {"fields": BOARD_FIELDS}
        elif kind == "card" and limit is None and "card_id" in selected:
            url, params = API + "/cards/" + quote(selected["card_id"], safe=""), {"fields": CARD_FIELDS}
        else:
            raise ProviderError("trello-unsupported-read")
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
                        401: "trello-reconnect-required",
                        403: "trello-access-denied",
                        404: "trello-resource-unavailable",
                        410: "trello-resource-unavailable",
                        429: "trello-rate-limited",
                    }.get(status, "trello-http-error")
                    if type(status) is int
                    else "trello-http-error"
                )
                raise ProviderError(code)
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("trello-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self._checkpoint(selected, authorized, deadline, grant)
                if type(chunk) is not bytes:
                    raise ProviderError("trello-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("trello-response-limit")
                chunks.append(chunk)
            raw = b"".join(chunks)
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict or "error" in value:
                raise ProviderError("trello-response-invalid")
            proof = {"sha256": sha256(raw).hexdigest(), "retrieved_at": _utc(self._clock())}
        except requests.RequestException:
            raise ProviderError("trello-network-error") from None
        except (ValueError, TypeError, AttributeError, UnicodeError, RecursionError, OverflowError):
            raise ProviderError("trello-response-invalid") from None
        finally:
            if response is not None:
                try:
                    response.close()
                except Exception:
                    pass
        self._checkpoint(selected, authorized, deadline, grant)
        return value, proof

    def _identity(self, selected, grant, authorized, deadline):
        value, proof = self._get("identity", selected, grant, authorized, deadline)
        if set(value) != {"id"} or trello_id(value["id"]) != grant.subject:
            raise ProviderError("trello-identity-mismatch")
        return proof

    def execute(self, operation, args, operation_id, authorized):
        selected = canonical_arguments(operation, args)
        board_id = selected["board_id"]
        card_id = selected.get("card_id")
        deadline = self._monotonic() + MAX_SECONDS
        grant, _ = self._checkpoint(selected, authorized, deadline)
        before_identity = self._identity(selected, grant, authorized, deadline)
        raw, before = self._get("board", selected, grant, authorized, deadline)
        board = _board(raw, board_id, grant.workspace_id)
        result = {"board": _projection(board), "board_before_response": before, "card_retrieved": False}
        if card_id is not None:
            binding = admitted_targets(grant.boards, grant.cards)[1][card_id]
            raw, card_before = self._get("card", selected, grant, authorized, deadline)
            card = _card(raw, binding)
            raw, card_after = self._get("card", selected, grant, authorized, deadline)
            if _card(raw, binding) != card:
                raise ProviderError("trello-card-changed")
            result |= {
                "card": _projection(card),
                "card_id": card_id,
                "list_id": binding.list_id,
                "card_before_response": card_before,
                "card_after_response": card_after,
                "card_retrieved": True,
            }
        raw, after = self._get("board", selected, grant, authorized, deadline)
        if _board(raw, board_id, grant.workspace_id) != board:
            raise ProviderError("trello-board-changed")
        after_identity = self._identity(selected, grant, authorized, deadline)
        self._checkpoint(selected, authorized, deadline, grant)
        result |= {
            "board_id": board_id,
            "workspace_id": grant.workspace_id,
            "account_id": self.account_id,
            "trello_subject": self.subject,
            "grant_namespace": NAMESPACE,
            "connection_revision": self.revision,
            "admission_epoch": self.account_epoch,
            "account_epoch": self.account_epoch,
            "source": SOURCE,
            "untrusted_content": True,
            "metadata_retention": RETENTION,
            "identity_before": before_identity,
            "identity_after": after_identity,
            "board_after_response": after,
            "content_retrieved": False,
            "comments_retrieved": False,
            "links_retrieved": False,
            "attachments_retrieved": False,
            "members_retrieved": False,
            "recipient_authorized": False,
            "auto_import": False,
        }
        return Evidence(PROVIDER, operation, card_id or board_id, _utc(self._clock()), result)


def _proof(value):
    try:
        common._check_source(value)
    except (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        raise ValueError() from None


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


def _check_board(value, board, workspace):
    if (
        type(value) is not dict
        or set(value) != {"board_id", "workspace_id", "name", "closed", "enterprise_owned"}
        or value["board_id"] != board
        or value["workspace_id"] != workspace
        or value["enterprise_owned"] is not False
        or type(value["closed"]) is not bool
    ):
        raise ValueError()
    _check_label(value["name"])


def _check_card(value, board, card, list_id):
    if (
        type(value) is not dict
        or set(value)
        != {
            "board_id",
            "card_id",
            "list_id",
            "name",
            "closed",
            "due_at",
            "due_complete",
            "last_activity_at",
            "card_type",
        }
        or value["board_id"] != board
        or value["card_id"] != card
        or value["list_id"] != list_id
        or value["card_type"] != "regular"
        or type(value["closed"]) is not bool
        or type(value["due_complete"]) is not bool
    ):
        raise ValueError()
    _check_label(value["name"])
    if value["due_at"] is not None:
        _timestamp(value["due_at"])
    _timestamp(value["last_activity_at"])


def _receipt_counts(operation, args, data):
    selected = canonical_arguments(operation, args)
    board, card = selected["board_id"], selected.get("card_id")
    expected = {
        "board_id",
        "workspace_id",
        "board",
        "board_before_response",
        "board_after_response",
        "card_retrieved",
        "account_id",
        "trello_subject",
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
        "comments_retrieved",
        "links_retrieved",
        "attachments_retrieved",
        "members_retrieved",
        "recipient_authorized",
        "auto_import",
    }
    if card is not None:
        expected |= {"card", "card_id", "list_id", "card_before_response", "card_after_response"}
    if type(data) is not dict or set(data) - {"task_epoch"} != expected:
        raise ValueError()
    if "task_epoch" in data and (type(data["task_epoch"]) is not int or data["task_epoch"] < 0):
        raise ValueError()
    if (
        data["board_id"] != board
        or data.get("card_id") != card
        or type(data["account_id"]) is not str
        or not _ACCOUNT.fullmatch(data["account_id"])
        or trello_id(data["trello_subject"]) != data["trello_subject"]
        or trello_id(data["workspace_id"]) != data["workspace_id"]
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
        or data["card_retrieved"] is not (operation == CARD_GET)
        or any(
            data[key] is not False
            for key in (
                "content_retrieved",
                "comments_retrieved",
                "links_retrieved",
                "attachments_retrieved",
                "members_retrieved",
                "recipient_authorized",
                "auto_import",
            )
        )
    ):
        raise ValueError()
    for key in ("identity_before", "identity_after", "board_before_response", "board_after_response"):
        _proof(data[key])
    _check_board(data["board"], board, data["workspace_id"])
    if card is not None:
        for key in ("card_before_response", "card_after_response"):
            _proof(data[key])
        _check_card(data["card"], board, card, trello_id(data["list_id"]))
    return None, False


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
        or evidence.external_id != selected.get("card_id", selected["board_id"])
        or evidence.verified is not True
    ):
        raise ValueError()
    _timestamp(evidence.retrieved_at)
    _receipt_counts(operation, args, evidence.data)
    return evidence


def transient_display(operation, args, evidence):
    try:
        data = _validated_evidence(operation, args, evidence).data
        display = {
            "metadata_retention": RETENTION,
            "board": {key: data["board"][key] for key in ("name", "closed", "enterprise_owned")},
            "card_retrieved": data["card_retrieved"],
        }
        if operation == CARD_GET:
            display["card"] = {
                key: data["card"][key]
                for key in ("name", "closed", "due_at", "due_complete", "last_activity_at", "card_type")
            }
        return json.loads(json.dumps(display, ensure_ascii=True))
    except (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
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
    except (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return None


def render_trello_receipt(operation, args, evidence, *, profile="friend"):
    """Transient-only status; no fetched names/dates in routine history."""
    try:
        _validated_evidence(operation, args, evidence)
        return (
            "I checked that Trello board's metadata."
            if operation == BOARD_GET
            else "I checked that Trello card's metadata, not its contents."
        )
    except (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return None
