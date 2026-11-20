"""Explicitly bound native text transport for the shared pilot."""

import hashlib
import re

from ..messages_conversation import (
    MessagesDelivery,
    messages_ingress_verifier,
    messages_outbound_submitter,
    messages_route_digest,
)
from .store import identity


class MessagesChannel:
    """Wrap trusted local transport resolvers. There is no public intake route."""

    def __init__(
        self, route, *, resolve, authorized, prepare, verify_delivery, transport="iMessage", owner=None
    ):
        if transport == "RCS" and (type(owner) is not str or not re.fullmatch(r"\+[1-9][0-9]{7,14}", owner)):
            raise ValueError("rcs-owner-required")
        if not callable(verify_delivery):
            raise ValueError("imessage-delivery-verifier-required")
        self.route = route
        self.transport, self.owner = transport, owner
        digest = messages_route_digest(route)
        self.route_key = digest if transport == "iMessage" else identity(transport, digest)
        self.authorized = authorized
        self._verify = messages_ingress_verifier(route, resolve, authorized=authorized, transport=transport)
        self._submit = messages_outbound_submitter(route, prepare, transport=transport)
        self._verify_delivery = verify_delivery

    def _binding(self, grant):
        return self.route_key + ":" + hashlib.sha256(grant.encode("ascii")).hexdigest()

    def _grant(self):
        try:
            grant = self.authorized(self.route)
        except Exception:
            return None
        if type(grant) is str and re.fullmatch(r"[A-Za-z0-9_.:-]{1,160}", grant):
            return grant
        return None

    def current(self, expected):
        binding = self.binding()
        return binding is not None and binding == expected

    def binding(self):
        grant = self._grant()
        return self._binding(grant) if grant is not None else None

    def provider_message_id(self, operation):
        return None

    def _receipt_id(self, identifier):
        return self.transport.lower() + ":" + identity(self.route_key, identifier)

    def receive(self, store, account_id, ingress):
        try:
            event = self._verify(ingress)
        except Exception:
            return "refused"
        if event is None or event.grant is None:
            return "refused"
        binding = self._binding(event.grant)
        return store.receive(
            account_id,
            self._receipt_id(event.identifier),
            event.text,
            messages_binding=binding,
            source_current=lambda: self.current(binding),
            source_owner=self.owner,
            **({"rcs_sent_at": event.sent_at} if self.transport == "RCS" else {}),
        )

    def submit(self, expected, operation, body, authorize):
        grant = self._grant()
        if grant is None or self._binding(grant) != expected:
            return False
        return self._submit(
            self.route, grant, operation, body, lambda: self.current(expected) and authorize()
        )

    def delivery(self, store, account_id, ingress):
        try:
            event = self._verify_delivery(ingress)
        except Exception:
            return "refused"
        if (
            type(event) is not MessagesDelivery
            or event.route != self.route
            or event.transport != self.transport
            or event.status not in ("delivered", "undelivered")
            or type(event.dispatch_id) is not str
        ):
            return "refused"
        if self.transport == "RCS":
            if not re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", event.dispatch_id):
                return "refused"
            operation = None
        elif re.fullmatch(r"[0-9a-f]{32}", event.dispatch_id):
            operation = event.dispatch_id
        else:
            return "refused"
        return store.delivery(
            account_id,
            operation,
            event.dispatch_id,
            event.status,
            messages_route=self.route_key,
            messages_transport=self.transport,
        )
