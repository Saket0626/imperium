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


_IMESSAGE_GUID = re.compile(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")
_ROUTE_BINDING = re.compile(r"([0-9a-f]{32}|[0-9a-f]{64}):[0-9a-f]{64}")


def messages_binding(route_key, grant):
    return route_key + ":" + hashlib.sha256(grant.encode("ascii")).hexdigest()


def approval_matches_review(arguments, approval_binding):
    """A fresh native approval can replace a grant on the same text thread."""
    reviewed = arguments.get("messages_binding")
    if arguments.get("voice_review_native"):
        return type(reviewed) is str and reviewed == approval_binding
    if reviewed is None:
        return True
    if type(reviewed) is not str or type(approval_binding) is not str:
        return False
    if reviewed == approval_binding:
        return True
    original = _ROUTE_BINDING.fullmatch(reviewed)
    approval = _ROUTE_BINDING.fullmatch(approval_binding)
    return original is not None and approval is not None and original[1] == approval[1]


class MessagesChannel:
    """Wrap trusted local transport resolvers. There is no public intake route."""

    def __init__(
        self,
        route,
        *,
        resolve,
        authorized,
        prepare,
        verify_delivery,
        transport="iMessage",
        owner=None,
        require_native_receipt=False,
    ):
        if transport == "RCS" and (type(owner) is not str or not re.fullmatch(r"\+[1-9][0-9]{7,14}", owner)):
            raise ValueError("rcs-owner-required")
        if not callable(verify_delivery):
            raise ValueError("imessage-delivery-verifier-required")
        if type(require_native_receipt) is not bool or (require_native_receipt and transport != "iMessage"):
            raise ValueError("invalid-imessage-native-receipt-mode")
        self.route = route
        self.transport, self.owner = transport, owner
        self.require_native_receipt = require_native_receipt
        digest = messages_route_digest(route)
        self.route_key = digest if transport == "iMessage" else identity(transport, digest)
        self.authorized = authorized
        self._resolve = resolve
        self._verify = messages_ingress_verifier(route, resolve, authorized=authorized, transport=transport)
        self._submit = messages_outbound_submitter(route, prepare, transport=transport)
        self._verify_delivery = verify_delivery

    def _binding(self, grant):
        return messages_binding(self.route_key, grant)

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

    def unseen_ingress(self, store, account_id, identifiers):
        """Use durable receipts to skip re-reading bodies while polling a native inbox."""
        receipts = {identifier: self._receipt_id(identifier) for identifier in identifiers}
        if not receipts:
            return ()
        placeholders = ",".join("?" for _ in receipts)
        with store.read_db(timeout=0.5) as db:
            seen = {
                row[0]
                for row in db.execute(
                    f"SELECT event_id FROM receipts WHERE account_id=? AND event_id IN ({placeholders})",
                    (account_id, *receipts.values()),
                )
            }
        return tuple(identifier for identifier, receipt in receipts.items() if receipt not in seen)

    def receive(self, store, account_id, ingress):
        try:
            event = self._verify(ingress)
        except Exception:
            return "refused"
        if event is None or event.grant is None:
            return "refused"
        binding = self._binding(event.grant)
        timing = {}
        if self.transport == "RCS":
            timing["rcs_sent_at"] = event.sent_at
        elif event.sent_at is not None:
            timing["imessage_sent_at"] = event.sent_at
        return store.receive(
            account_id,
            self._receipt_id(event.identifier),
            event.text,
            messages_binding=binding,
            source_current=lambda: self.current(binding),
            source_owner=self.owner,
            **timing,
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
            or event.status not in ("accepted", "delivered", "undelivered", "uncertain")
            or (event.status == "uncertain" and self.transport != "RCS")
            or type(event.dispatch_id) is not str
        ):
            return "refused"
        native = event.native_message_id
        if native is not None:
            if (
                self.transport != "iMessage"
                or type(native) is not str
                or not _IMESSAGE_GUID.fullmatch(native)
            ):
                return "refused"
            native = native.lower()
        if self.transport == "RCS":
            if not re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", event.dispatch_id):
                return "refused"
            operation = None
        elif re.fullmatch(r"[0-9a-f]{32}", event.dispatch_id):
            operation = event.dispatch_id
        else:
            return "refused"
        if event.status == "accepted":
            if operation is None or native is None:
                return "refused"
            return store.bind_imessage_receipt(account_id, operation, self.route_key, native)
        return store.delivery(
            account_id,
            operation,
            event.dispatch_id,
            event.status,
            messages_route=self.route_key,
            messages_transport=self.transport,
            imessage_message_id=native,
        )
