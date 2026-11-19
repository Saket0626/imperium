"""Local, explicitly bound iMessage transport for the shared pilot."""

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

    def __init__(self, route, *, resolve, authorized, prepare, verify_delivery):
        if not callable(verify_delivery):
            raise ValueError("imessage-delivery-verifier-required")
        self.route = route
        self.route_key = messages_route_digest(route)
        self.authorized = authorized
        self._verify = messages_ingress_verifier(route, resolve, authorized=authorized)
        self._submit = messages_outbound_submitter(route, prepare)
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
            "imessage:" + identity(self.route_key, event.identifier),
            event.text,
            messages_binding=binding,
            source_current=lambda: self.current(binding),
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
            or event.transport != "iMessage"
            or event.status not in ("delivered", "undelivered")
            or type(event.dispatch_id) is not str
            or not re.fullmatch(r"[0-9a-f]{32}", event.dispatch_id)
        ):
            return "refused"
        return store.delivery(
            account_id, event.dispatch_id, event.dispatch_id, event.status, messages_route=self.route_key
        )
