"""Dedicated reviewed conditional Calendar cancellation. No generic capability exposure."""

from urllib.parse import quote
import requests

from . import google as g
from .calendar_personal_event import snapshot, digest as event_digest
from .contracts import ProviderError

OPERATION = "calendar.cancel"
_STATUS = "verified-cancelled-event"


def operation_digest(owner, args, subject):
    return g._digest({"operation": OPERATION, "args": args, "subject": subject})


def _raw(connector, authority, url, *, delete=False, etag=None, credentials=None):
    """Exact transport with empty delete success and explicit deleted tombstone."""
    try:
        allowed = (
            connector._credentials([g.CALENDAR_EVENTS], authority) if credentials is None else credentials
        )
        connector._require_connection_ready()
        g._require_authorized(authority)
        if connector.tokens.revision(connector.account_id) != allowed["_revision"]:
            raise ProviderError("connection-changed")
        headers = {"Authorization": "Bearer " + allowed["access_token"], "Accept": "application/json"}
        if delete:
            if not callable(authority.before_submit):
                raise ProviderError("calendar-cancellation-review-required")
            authority.before_submit()
            g._require_authorized(authority)
            connector._connection(authority)
            headers["If-Match"] = etag
    except ProviderError as error:
        if delete:
            raise g._GoogleWriteNotStarted(error.code) from None
        raise
    response = None
    try:
        response = connector.session.request(
            "DELETE" if delete else "GET",
            url,
            timeout=g.TIMEOUT,
            allow_redirects=False,
            stream=True,
            headers=headers,
            **({"params": {"sendUpdates": "none"}} if delete else {}),
        )
        status = response.status_code
        if status == 401:
            connector.tokens.revoke(connector.account_id, expected_revision=allowed["_revision"])
            raise ProviderError("google-unauthorized")
        if delete:
            if status == 412:
                return "rejected"
            if status == 204:
                if any(chunk for chunk in response.iter_content(1024)):
                    raise ProviderError("calendar-cancellation-response-invalid", uncertain=True)
                return "accepted"
            # No other status proves acceptance or the absence of an effect.
            raise ProviderError("calendar-cancellation-outcome-unconfirmed", uncertain=True)
        if status not in {200, 410}:
            raise ProviderError("calendar-cancellation-readback-unavailable", uncertain=True)
        result = g._read_json_body(response)
        g._require_authorized(authority)
        connector._connection(authority)
        if status == 410:
            error = result.get("error")
            if (
                type(error) is not dict
                or error.get("code") != 410
                or type(error.get("errors")) is not list
                or len(error["errors"]) != 1
            ):
                raise ProviderError("calendar-cancellation-readback-unavailable", uncertain=True)
            detail = error["errors"][0]
            if (
                type(detail) is not dict
                or detail.get("reason") != "deleted"
                or detail.get("domain") != "global"
            ):
                raise ProviderError("calendar-cancellation-readback-unavailable", uncertain=True)
            return "deleted-resource-410", None
        return "resource", result
    except requests.RequestException:
        raise ProviderError("calendar-cancellation-outcome-unconfirmed", uncertain=True) from None
    finally:
        if response is not None:
            response.close()


def _url(args):
    return g.CALENDAR_URL + "/calendars/primary/events/" + quote(args["event_id"], safe="")


def _readback(connector, authority, args, metadata, operation_id, digest, state):
    """Only after exact durable reservation; GET cancelled state never retries DELETE."""
    proof, item = _raw(connector, authority, _url(args))
    if proof == "resource":
        if (
            type(item) is not dict
            or item.get("id") != args["event_id"]
            or item.get("status") != "cancelled"
            or item.get("recurringEventId")
            or item.get("originalStartTime")
        ):
            raise ProviderError("calendar-cancellation-outcome-unconfirmed", uncertain=True)
        proof = "cancelled-resource"
    if not state or state.get("state") not in {"reserved", "accepted", "uncertain"}:
        raise ProviderError("calendar-cancellation-reconciliation-unavailable", uncertain=True)
    accepted = state.get("state") == "accepted" and state.get("payload") == {
        "accepted": True,
        "source_identity_digest": metadata["source_identity_digest"],
    }
    if (
        state["state"] == "accepted"
        and not accepted
        or state["state"] != "accepted"
        and state.get("payload") is not None
    ):
        raise ProviderError("calendar-cancellation-reconciliation-unavailable", uncertain=True)
    evidence = connector._evidence(
        OPERATION,
        args["event_id"],
        {
            "calendar_id": "primary",
            "event_id": args["event_id"],
            "status": _STATUS,
            "provider_accepted": accepted,
            "observed_cancelled": True,
            "verification": proof,
            "source_identity_digest": metadata["source_identity_digest"],
        },
    )
    return connector._finish_verified(operation_id, digest, evidence, authority)


def execute(
    connector, args, metadata, creation_args, operation_id, authorized, *, before_write, before_submit
):
    """One conditional DELETE at most, with current identity and protected proof."""
    if (
        not isinstance(connector, g.GoogleConnector)
        or not callable(before_write)
        or not callable(before_submit)
    ):
        raise ProviderError("calendar-cancellation-review-required")
    authority = g._GoogleAuthority(
        authorized, connector.tokens.revision(connector.account_id), before_write, before_submit
    )
    record = connector._credentials([g.CALENDAR_EVENTS], authority)
    digest = operation_digest(connector.account_id, args, record["subject"])
    saved = connector.tokens.operation(connector.account_id, operation_id, digest)
    if saved:
        if saved["state"] == "verified":
            return connector._saved_evidence(saved["payload"], authority)
        # No resend or automatic recovery. Only explicit separate GET-only reconciliation.
        raise ProviderError(
            "calendar-cancellation-reconciliation-required",
            uncertain=saved["state"] not in {"rejected", "not-submitted"},
        )
    current = connector._call([g.CALENDAR_EVENTS], authority, "GET", _url(args))
    selected = snapshot(current)
    creation_id = metadata["creation_action_id"]
    operation_hash = g._digest([connector.account_id, creation_id])
    creation_digest = g._digest(
        {"operation": "calendar.create", "args": creation_args, "subject": record["subject"]}
    )
    private = (
        current.get("extendedProperties", {}).get("private", {})
        if type(current.get("extendedProperties", {})) is dict
        else {}
    )
    if (
        selected is None
        or event_digest(selected) != metadata["source_identity_digest"]
        or selected["etag"] != args["etag"]
        or selected["event_id"] != args["event_id"]
        or selected["event_id"] != operation_hash
        or type(private) is not dict
        or private.get("vanceOperation") != operation_hash
        or private.get("vanceDigest") != creation_digest
        or type(current.get("creator")) is not dict
        or current["creator"].get("self") is not True
    ):
        raise ProviderError("calendar-cancellation-source-changed")
    reservation, credentials = connector._reserve_write([g.CALENDAR_EVENTS], authority, operation_id, digest)
    if reservation["state"] != "new":
        raise ProviderError("calendar-cancellation-reconciliation-required", uncertain=True)
    try:
        result = _raw(
            connector, authority, _url(args), delete=True, etag=args["etag"], credentials=credentials
        )
    except g._GoogleWriteNotStarted as error:
        connector.tokens.finish(connector.account_id, operation_id, digest, "not-submitted")
        raise ProviderError(error.code) from None
    except ProviderError:
        connector.tokens.finish(connector.account_id, operation_id, digest, "uncertain")
    else:
        if result == "rejected":
            connector.tokens.finish(connector.account_id, operation_id, digest, "rejected")
            raise ProviderError("calendar-version-changed")
        connector.tokens.finish(
            connector.account_id,
            operation_id,
            digest,
            "accepted",
            {
                "accepted": True,
                "source_identity_digest": metadata["source_identity_digest"],
            },
        )
    try:
        state = connector.tokens.operation(connector.account_id, operation_id, digest)
        return _readback(connector, authority, args, metadata, operation_id, digest, state)
    except ProviderError:
        raise ProviderError("calendar-cancellation-outcome-unconfirmed", uncertain=True) from None


def reconcile(connector, args, metadata, operation_id, authorized):
    """Explicit fresh read-only check, never a DELETE or identity search."""
    authority = g._GoogleAuthority(authorized, connector.tokens.revision(connector.account_id))
    record = connector._credentials([g.CALENDAR_EVENTS], authority)
    digest = operation_digest(connector.account_id, args, record["subject"])
    state = connector.tokens.operation(connector.account_id, operation_id, digest)
    if not state or state["state"] not in {"reserved", "uncertain", "accepted", "verified"}:
        raise ProviderError("calendar-cancellation-reconciliation-unavailable")
    if state["state"] == "verified":
        return connector._saved_evidence(state["payload"], authority)
    return _readback(connector, authority, args, metadata, operation_id, digest, state)


def receipt_matches(evidence, args, metadata):
    try:
        return (
            evidence.verified is True
            and evidence.provider == "google"
            and evidence.operation == OPERATION
            and evidence.external_id == args["event_id"]
            and evidence.data
            == {
                "calendar_id": "primary",
                "event_id": args["event_id"],
                "status": _STATUS,
                "provider_accepted": evidence.data["provider_accepted"],
                "observed_cancelled": True,
                "verification": evidence.data["verification"],
                "source_identity_digest": metadata["source_identity_digest"],
            }
            and type(evidence.data["provider_accepted"]) is bool
            and evidence.data["verification"] in {"cancelled-resource", "deleted-resource-410"}
        )
    except (TypeError, ValueError, KeyError, AttributeError):
        return False
