"""Closed, single-owner Telegram Bot API transport boundary.

This optional app-to-app fallback is not SMS, iMessage or business RCS.
No polling, account pairing, or external send starts merely by importing it.
The caller must own a durable cursor, exact route admission and dispatch
authorization. Bot API acceptance is never handset delivery evidence.
"""

from dataclasses import dataclass
from hashlib import sha256
import json
import math
import re
import time
from typing import Any

import requests

from .contracts import ProviderError
from .provider_time import fresh_provider_time


API = "https://api.telegram.org"
MAX_ID = (1 << 52) - 1
MAX_RESPONSE = 1_048_576
MAX_UPDATE = MAX_ID
TOKEN = re.compile(r"([1-9][0-9]{0,15}):[A-Za-z0-9_-]{20,128}\Z")


def positive_id(value, *, maximum=MAX_ID) -> bool:
    return type(value) is int and 1 <= value <= maximum


def valid_text(value, maximum):
    if type(value) is not str or not value.strip() or len(value) > maximum or "\x00" in value:
        return False
    try:
        return bool(value.encode("utf-8"))
    except UnicodeError:
        return False


@dataclass(frozen=True)
class OwnerRoute:
    bot_id: int
    user_id: int
    chat_id: int
    revision: int
    input_since: float
    expires_at: float

    def __post_init__(self):
        if (
            not all(positive_id(value) for value in (self.bot_id, self.user_id, self.chat_id, self.revision))
            or self.user_id != self.chat_id
            or self.bot_id == self.user_id
            or type(self.input_since) not in (float, int)
            or type(self.expires_at) not in (float, int)
            or not math.isfinite(self.input_since)
            or not math.isfinite(self.expires_at)
            or not 0 < self.input_since < self.expires_at
        ):
            raise ValueError("telegram-owner-route-invalid")

    def active(self, now):
        return self.input_since <= now < self.expires_at


@dataclass(frozen=True)
class Incoming:
    update_id: int
    message_id: int
    sent_at: int
    text: str
    reply_message_id: int | None = None
    reply_text_sha256: str | None = None
    reply_provider_sent_at: int | None = None


@dataclass(frozen=True)
class Update:
    update_id: int
    incoming: Incoming | None  # No unrelated sender text is returned or persisted.


@dataclass(frozen=True)
class Accepted:
    message_id: int
    sent_at: int
    body_sha256: str
    delivery: str = "unknown"


def _private_chat(value, route):
    return (
        type(value) is dict
        and value.get("type") == "private"
        and type(value.get("id")) is int
        and value["id"] == route.chat_id
    )


def _sender(value, identity, bot):
    return (
        type(value) is dict
        and type(value.get("id")) is int
        and value["id"] == identity
        and value.get("is_bot") is bot
    )


def _incoming(raw, route, now):
    message = raw.get("message")
    if (
        type(message) is not dict
        or not _private_chat(message.get("chat"), route)
        or not _sender(message.get("from"), route.user_id, False)
    ):
        return None
    if any(
        key in message
        for key in (
            "forward_origin",
            "forward_date",
            "sender_chat",
            "via_bot",
            "business_connection_id",
            "is_automatic_forward",
            "paid_star_count",
            "external_reply",
        )
    ):
        return None
    sent_at, message_id, text = message.get("date"), message.get("message_id"), message.get("text")
    if (
        type(message_id) is not int
        or not positive_id(message_id)
        or type(sent_at) is not int
        or sent_at <= route.input_since
        or not fresh_provider_time(sent_at, now)
        or type(text) is not str
        or text.strip().startswith("/start ")
        or not valid_text(text, 1600)
    ):
        return None
    # A reply to an earlier bot message may later be reconciled to an exact
    # saved review. This observation alone cannot grant approval or claim
    # delivery. A pasted quote or content from a different chat is not proof.
    prior = message.get("reply_to_message")
    prior_id = prior_digest = prior_date = None
    if (
        type(prior) is dict
        and _private_chat(prior.get("chat"), route)
        and _sender(prior.get("from"), route.bot_id, True)
        and positive_id(prior.get("message_id"))
        and prior["message_id"] < message_id
        and valid_text(prior.get("text"), 4096)
        and type(prior.get("date")) is int
        and route.input_since < prior["date"] <= sent_at
    ):
        prior_id = prior["message_id"]
        prior_digest = sha256(prior["text"].encode("utf-8")).hexdigest()
        prior_date = prior["date"]
    return Incoming(raw["update_id"], message_id, sent_at, text, prior_id, prior_digest, prior_date)


class TelegramAPI:
    """Fixed Telegram HTTPS boundary, requiring an explicit current host scope."""

    def __init__(self, bot_id: int, token: str, *, active, session=None, clock=time.time):
        match = TOKEN.fullmatch(token) if type(token) is str else None
        if match is None or not positive_id(bot_id) or int(match[1]) != bot_id or not callable(active):
            raise ValueError("telegram-bot-credential-invalid")
        self.bot_id, self._token, self.clock, self._active = bot_id, token, clock, active
        self._own_session = session is None
        self._session = session if session is not None else requests.Session()
        if self._own_session:
            self._session.trust_env = False

    def close(self):
        if self._own_session:
            self._session.close()

    def _call(self, method, payload, *, wait=0, write=False):
        if method not in {"getMe", "getWebhookInfo", "getUpdates", "sendMessage"}:
            raise ValueError("telegram-method-not-admitted")
        if not self._active():
            raise ProviderError("telegram-route-expired")
        # Telegram requires the credential in this fixed TLS path. Never
        # propagate exceptions containing the request URL/credentials/body.
        try:
            with self._session.post(
                API + "/bot" + self._token + "/" + method,
                json=payload,
                headers={"Accept": "application/json"},
                allow_redirects=False,
                stream=True,
                timeout=(5, 7 + wait),
            ) as response:
                status = response.status_code
                if response.headers.get("Content-Type", "").split(";", 1)[0].lower() != "application/json":
                    raise ProviderError("telegram-response-unverified", uncertain=write)
                buffer = bytearray()
                for chunk in response.iter_content(65536):
                    if len(buffer) + len(chunk) > MAX_RESPONSE:
                        raise ProviderError("telegram-response-too-large", uncertain=write)
                    buffer.extend(chunk)
                data = json.loads(buffer)
        except ProviderError:
            raise
        except (requests.RequestException, OSError, UnicodeError, ValueError, TypeError):
            raise ProviderError("telegram-request-unavailable", uncertain=write) from None
        if type(data) is not dict or type(data.get("ok")) is not bool:
            raise ProviderError("telegram-response-unverified", uncertain=write)
        if status != 200 or not data["ok"]:
            # A valid explicit client rejection proves this request did not
            # succeed. No automatic replay; the executor must decide. A server
            # timeout or ambiguous response is never a rejection proof.
            refused = 400 <= status < 500 and not data["ok"] and data.get("error_code") == status
            raise ProviderError(
                "telegram-request-refused" if refused else "telegram-response-unverified",
                uncertain=write and not refused,
            )
        if "result" not in data:
            raise ProviderError("telegram-response-unverified", uncertain=write)
        return data["result"]

    def verify_bot(self):
        result = self._call("getMe", {})
        if not _sender(result, self.bot_id, True):
            raise ProviderError("telegram-bot-identity-mismatch")
        return result

    def verify_polling(self):
        identity = self.verify_bot()
        webhook = self._call("getWebhookInfo", {})
        if type(webhook) is not dict or webhook.get("url") != "":
            # Never remove the owner's existing webhook or consume its queue.
            raise ProviderError("telegram-polling-unavailable")
        return identity


class TelegramBotTransport(TelegramAPI):
    """A paired exact owner route; all work authority remains outside the model."""

    def __init__(self, route: OwnerRoute, token: str, *, session=None, clock=time.time):
        self.route = route
        super().__init__(
            route.bot_id, token, active=lambda: route.active(clock()), session=session, clock=clock
        )

    def poll(self, offset: int | None, *, wait=15, limit=20, current):
        if (
            (offset is not None and not positive_id(offset, maximum=MAX_UPDATE + 1))
            or type(wait) is not int
            or not 0 <= wait <= 25
            or type(limit) is not int
            or not 1 <= limit <= 30
        ):
            raise ValueError("telegram-poll-range-invalid")
        if not current():
            raise ProviderError("telegram-route-expired")
        self.verify_polling()
        if not current():
            raise ProviderError("telegram-route-expired")
        options: dict[str, Any] = {"timeout": wait, "limit": limit, "allowed_updates": ["message"]}
        if offset is not None:
            options["offset"] = offset
        result = self._call("getUpdates", options, wait=wait)
        if type(result) is not list or len(result) > limit:
            raise ProviderError("telegram-update-batch-invalid")
        updates: list[Update] = []
        previous = None
        now = self.clock()
        for item in result:
            if type(item) is not dict or not positive_id(item.get("update_id"), maximum=MAX_UPDATE):
                raise ProviderError("telegram-update-batch-invalid")
            update_id = item["update_id"]
            if (offset is not None and update_id < offset) or (
                previous is not None and update_id <= previous
            ):
                raise ProviderError("telegram-update-order-unverified")
            previous = update_id
            updates.append(Update(update_id, _incoming(item, self.route, now)))
        if not current() or not self.route.active(self.clock()):
            raise ProviderError("telegram-route-expired")
        return tuple(updates)

    def send(self, text, *, current, authorize):
        if not valid_text(text, 4096):
            raise ValueError("telegram-text-invalid")
        if not current():
            raise ProviderError("telegram-route-expired")
        self.verify_bot()
        if not current() or not authorize() or not current() or not self.route.active(self.clock()):
            raise ProviderError("telegram-dispatch-not-authorized")
        result = self._call(
            "sendMessage",
            {
                "chat_id": self.route.chat_id,
                "text": text,
                "allow_paid_broadcast": False,
                "link_preview_options": {"is_disabled": True},
            },
            write=True,
        )
        if (
            type(result) is not dict
            or not _private_chat(result.get("chat"), self.route)
            or not _sender(result.get("from"), self.route.bot_id, True)
            or not positive_id(result.get("message_id"))
            or result.get("text") != text
            or type(result.get("date")) is not int
            or not fresh_provider_time(result["date"], self.clock())
        ):
            raise ProviderError("telegram-acceptance-unverified", uncertain=True)
        # Even if route revocation races the response, preserve acceptance
        # evidence of the exact issued POST; it cannot authorize another send.
        return Accepted(result["message_id"], result["date"], sha256(text.encode("utf-8")).hexdigest())
