"""Opt-in Google RCS for Business text route for an accepted owner test device.

A caller supplies current local tester evidence and an authenticated POST
transport. There is no provisioning, public webhook, credential discovery, or
fallback. A successful POST is submission evidence only.
"""

import base64
from dataclasses import dataclass
import hmac
import json
import math
import re
import time
from uuid import NAMESPACE_URL, UUID, uuid5

import requests

from ..messages_conversation import (
    MessagesDelivery,
    MessagesIngressProof,
    MessagesOutboundRoute,
    MessagesRoute,
    _valid_message_text,
)
from .contracts import ProviderError
from .messages import MessagesChannel
from .provider_time import fresh_provider_time, parse_provider_time
from .store import OPT_OUT_WORDS, identity

_HOSTS = {
    "us": "us-rcsbusinessmessaging.googleapis.com",
    "europe": "europe-rcsbusinessmessaging.googleapis.com",
    "asia": "asia-rcsbusinessmessaging.googleapis.com",
}
_AGENT = re.compile(r"[A-Za-z0-9_-]{1,128}@rbm\.goog\Z")
_PHONE = re.compile(r"\+[1-9][0-9]{7,14}\Z")
_ID = re.compile(r"[0-9a-f]{32}\Z")
_MAX_WEBHOOK_BYTES = 65536
_REPLY_TTL = "300s"


def valid_rbm_address(agent, owner, region):
    return (
        type(agent) is str
        and _AGENT.fullmatch(agent) is not None
        and type(owner) is str
        and _PHONE.fullmatch(owner) is not None
        and type(region) is str
        and region in _HOSTS
    )


def valid_rbm_webhook_token(token):
    return type(token) is str and 16 <= len(token) <= 256 and token.isascii() and token.isprintable()


@dataclass(frozen=True)
class RbmTesterGrant:
    agent: str
    phone: str
    status: str
    revision: str
    expires_at: float
    input_since: float | None = None


@dataclass(frozen=True)
class RbmWebhook:
    body: bytes
    signature: str


def _unique(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("duplicate-rbm-field")
        value[key] = item
    return value


def _signed_data(ingress, key):
    if (
        type(ingress) is not RbmWebhook
        or type(ingress.body) is not bytes
        or not 1 <= len(ingress.body) <= _MAX_WEBHOOK_BYTES
        or type(ingress.signature) is not str
        or len(ingress.signature) != 88
        or not ingress.signature.isascii()
    ):
        return None
    try:
        envelope = json.loads(ingress.body, object_pairs_hook=_unique)
        data = envelope["message"]["data"]
        if type(data) is not str:
            return None
        raw = base64.b64decode(data, validate=True)
        expected = base64.b64encode(hmac.digest(key, raw, "sha512")).decode("ascii")
        if not hmac.compare_digest(ingress.signature, expected):
            return None
        event = json.loads(raw, object_pairs_hook=_unique)
        return event if type(event) is dict else None
    except (ValueError, KeyError, TypeError, RecursionError):
        return None


def plain_text(event):
    if "eventType" not in event and not {"suggestionResponse", "userFile", "location"} & event.keys():
        text = event.get("text")
        if type(text) is str and "\x00" not in text:
            return text
    return None


def is_opt_out(text):
    return text is not None and text.strip().upper() in OPT_OUT_WORDS


class RbmChannel(MessagesChannel):
    """Bind authenticated RBM callbacks and durable RCS sends to one exact owner."""

    def __init__(
        self,
        agent,
        owner,
        *,
        region,
        webhook_token,
        tester_grant,
        post,
        clock=time.time,
        submission_observer=None,
    ):
        if (
            not valid_rbm_address(agent, owner, region)
            or not valid_rbm_webhook_token(webhook_token)
            or not callable(tester_grant)
            or not callable(post)
            or (submission_observer is not None and not callable(submission_observer))
        ):
            raise ValueError("invalid-rbm-tester-route")
        self.agent = agent
        self._url = f"https://{_HOSTS[region]}/v1/phones/{owner}/agentMessages"
        self._key = webhook_token.encode("ascii")
        self._tester_grant, self._post, self._clock = tester_grant, post, clock
        self._submission_observer = submission_observer
        route = MessagesRoute("google-rbm", identity(agent), identity(owner))
        super().__init__(
            route,
            transport="RCS",
            owner=owner,
            resolve=self._resolve_event,
            authorized=self._authorized,
            prepare=self._prepare,
            verify_delivery=self._resolve_delivery,
        )

    def _active_tester(self):
        proof = self._tester_grant(self.agent, self.owner)
        if (
            type(proof) is RbmTesterGrant
            and (proof.agent, proof.phone, proof.status) == (self.agent, self.owner, "ACCEPTED")
            and type(proof.expires_at) in (int, float)
            and math.isfinite(proof.expires_at)
            and proof.expires_at > self._clock()
            and (
                proof.input_since is None
                or (type(proof.input_since) in (int, float) and math.isfinite(proof.input_since))
            )
        ):
            return proof
        return None

    def _authorized(self, _):
        proof = self._active_tester()
        return proof.revision if proof is not None else None

    def receive(self, store, account_id, ingress):
        event = _signed_data(ingress, self._key)
        if not event or (event.get("agentId"), event.get("senderPhoneNumber")) != (self.agent, self.owner):
            return "refused"
        unsubscribe = event.get("eventType") == "UNSUBSCRIBE"
        text = plain_text(event)
        if unsubscribe or is_opt_out(text):
            identifier = event.get("eventId" if unsubscribe else "messageId")
            if type(identifier) is not str or not 1 <= len(identifier) <= 256:
                return "refused"
            try:
                event_id = "rcs:" + (
                    identity(self.route_key, "UNSUBSCRIBE", identifier)
                    if unsubscribe
                    else identity(self.route_key, identity(identifier))
                )
            except UnicodeError:
                return "refused"
            return store.receive(
                account_id, event_id, "STOP" if unsubscribe else text, source_owner=self.owner
            )
        arrived = self._clock()
        disposition = super().receive(store, account_id, (event, arrived))
        if disposition != "refused":
            return disposition
        text, sent_at = self._fresh_input(event)
        identifier = event.get("messageId")
        if (
            sent_at is not None
            and _valid_message_text(identifier, 1024)
            and len(identifier) <= 256
            and _valid_message_text(text, 1024)
            and self._discard_during_gap(
                account_id, self._receipt_id(identity(identifier)), text, arrived, sent_at
            )
        ):
            return "stale-inbound"
        return disposition

    def _discard_during_gap(self, account_id, receipt, text, arrived, sent_at):
        return False

    def _fresh_input(self, event):
        text, sent_at = plain_text(event), parse_provider_time(event.get("sendTime"))
        return (
            (text, sent_at)
            if text is not None and fresh_provider_time(sent_at, self._clock())
            else (None, None)
        )

    def fresh_text(self, event):
        return self._fresh_input(event)[0]

    def _resolve_event(self, incoming):
        event, arrived = incoming
        identifier = event.get("messageId")
        text, sent_at = self._fresh_input(event)
        if type(identifier) is not str or not 1 <= len(identifier) <= 256 or text is None or sent_at is None:
            return None
        proof = self._active_tester()
        if proof is None or (proof.input_since is not None and min(sent_at, arrived) <= proof.input_since):
            return None
        return MessagesIngressProof(
            self.route,
            identity(identifier),
            "incoming",
            "RCS",
            True,
            proof.revision,
            lambda: text,
            sent_at=sent_at,
        )

    def _resolve_delivery(self, ingress):
        event = _signed_data(ingress, self._key)
        if not event or event.get("agentId") != self.agent:
            return None
        kind = event.get("eventType")
        if kind == "DELIVERED" and event.get("senderPhoneNumber") == self.owner:
            status = "delivered"
        elif kind == "TTL_EXPIRATION_REVOKED" and event.get("phoneNumber") == self.owner:
            status = "undelivered"
        elif kind == "TTL_EXPIRATION_REVOKE_FAILED" and event.get("phoneNumber") == self.owner:
            status = "uncertain"
        else:
            return None
        message_id = event.get("messageId")
        if type(message_id) is not str or len(message_id) != 36:
            return None
        try:
            operation = UUID(message_id)
        except ValueError:
            return None
        if str(operation) != message_id or operation.version != 5:
            return None
        return MessagesDelivery(self.route, message_id, status, "RCS")

    def _prepare(self, route, _):
        return MessagesOutboundRoute(route, "RCS", True, False, self._send)

    def provider_message_id(self, operation):
        if not _ID.fullmatch(operation):
            raise ProviderError("rcs-invalid-dispatch-id")
        return str(uuid5(NAMESPACE_URL, f"vance-rbm:{self.route_key}:{operation}"))

    def _send(self, operation, text):
        message_id = self.provider_message_id(operation)
        try:
            response = self._post(
                self._url,
                params={"messageId": message_id, "agentId": self.agent.removesuffix("@rbm.goog")},
                json={
                    "contentMessage": {"text": text},
                    "messageTrafficType": "SERVICEREQUEST",
                    "ttl": _REPLY_TTL,
                },
                timeout=(5, 15),
                allow_redirects=False,
            )
            try:
                status = response.status_code
                if self._submission_observer is not None and type(status) is int:
                    correlations = {}
                    for key in ("x-request-id", "x-goog-request-id"):
                        value = getattr(response, "headers", {}).get(key)
                        if type(value) is str and re.fullmatch(r"[A-Za-z0-9._:/-]{1,128}", value):
                            correlations[key] = value
                    self._submission_observer(
                        operation,
                        {"phase": "http-response", "status": status, "correlations": correlations},
                    )
                if type(status) is int and 400 <= status < 500 and status not in (408, 409, 429):
                    raise ProviderError("rcs-rejected")
                if status != 200:
                    return False
                result = response.json()
                return (
                    type(result) is dict
                    and result.get("name") == f"phones/{self.owner}/agentMessages/{message_id}"
                )
            finally:
                response.close()
        except (OSError, ValueError, requests.RequestException):
            return False
