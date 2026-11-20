"""Bounded Google RBM callback route for explicitly configured pilot accounts."""

import hmac
import json
import re
import sqlite3

from .rbm import RbmWebhook, _signed_data, _unique, is_opt_out, plain_text

_CONTENT_TYPE = re.compile(r"application/json(?:;\s*charset=utf-8)?\Z", re.I)
_LENGTH = re.compile(r"[1-9][0-9]{0,4}\Z")
_MAX_BYTES = 24576


class RbmHttp:
    def __init__(self, channel, store, account_id, *, on_agent_event=None):
        self.channel, self.store, self.account_id = channel, store, account_id
        self.on_agent_event = on_agent_event
        self.path = f"/rcs/{account_id}/callback"

    def _verification(self, body):
        value = json.loads(body, object_pairs_hook=_unique)
        if type(value) is not dict or set(value) != {"clientToken", "secret"}:
            return None
        token, challenge = value["clientToken"], value["secret"]
        if (
            type(token) is str
            and token.isascii()
            and hmac.compare_digest(token.encode("ascii"), self.channel._key)
            and type(challenge) is str
            and 1 <= len(challenge) <= 512
            and challenge.isascii()
            and challenge.isprintable()
        ):
            return challenge.encode("ascii")
        return None

    def _message(self, envelope):
        event = _signed_data(envelope, self.channel._key)
        if event is None:
            return "403 Forbidden"
        if event.get("agentId") != self.channel.agent:
            return "200 OK"
        kind = event.get("eventType")
        if kind in ("DELIVERED", "TTL_EXPIRATION_REVOKED"):
            self.channel.delivery(self.store, self.account_id, envelope)
        elif event.get("senderPhoneNumber") == self.channel.owner:
            if kind in (None, "UNSUBSCRIBE"):
                text = plain_text(event)
                needs_tester = text is not None and not is_opt_out(text)
                if needs_tester and self.channel.fresh_text(event) is None:
                    return "200 OK"
                if needs_tester and not self.channel.binding():
                    return "503 Service Unavailable"
                disposition = self.channel.receive(self.store, self.account_id, envelope)
                if (
                    disposition == "refused"
                    and needs_tester
                    and self.channel.fresh_text(event) is not None
                    and not self.channel.binding()
                ):
                    return "503 Service Unavailable"
        return "200 OK"

    def __call__(self, environ, start_response):
        status, payload = "400 Bad Request", b""
        length = environ.get("CONTENT_LENGTH", "")
        try:
            if (
                environ.get("PATH_INFO") != self.path
                or environ.get("REQUEST_METHOD") != "POST"
                or environ.get("QUERY_STRING")
                or environ.get("SCRIPT_NAME")
            ):
                status = "404 Not Found"
            elif not _CONTENT_TYPE.fullmatch(environ.get("CONTENT_TYPE", "")):
                status = "415 Unsupported Media Type"
            elif _LENGTH.fullmatch(length) and int(length) <= _MAX_BYTES:
                raw = environ["wsgi.input"].read(int(length))
                if len(raw) == int(length):
                    kind = environ.get("HTTP_X_GOOG_WEBHOOK_TYPE", "")
                    if kind == "verification":
                        challenge = self._verification(raw)
                        status = "200 OK" if challenge is not None else "403 Forbidden"
                        payload = challenge or b""
                    elif kind == "message_callback":
                        status = self._message(RbmWebhook(raw, environ.get("HTTP_X_GOOG_SIGNATURE", "")))
                    elif kind == "agent_callback":
                        envelope = RbmWebhook(raw, environ.get("HTTP_X_GOOG_SIGNATURE", ""))
                        event = _signed_data(envelope, self.channel._key)
                        if event is None:
                            status = "403 Forbidden"
                        else:
                            if self.on_agent_event is not None:
                                self.on_agent_event(event)
                            status = "200 OK"
        except (ValueError, RecursionError):
            status = "400 Bad Request"
        except sqlite3.OperationalError:
            status = "503 Service Unavailable"
        start_response(
            status,
            [
                ("Content-Type", "text/plain"),
                ("Cache-Control", "no-store"),
                ("Content-Length", str(len(payload))),
            ],
        )
        return [payload]
