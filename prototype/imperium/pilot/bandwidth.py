"""Owner-only Bandwidth Build SMS and authenticated JSON callbacks.

The Build trial is deliberately separate from the full paid API. Each durable
SMS task supplies one ASCII segment; this adapter never splits or retries a
message submission. An authenticated callback, not HTTP 202, proves delivery.
"""

import base64
import binascii
from collections.abc import Mapping
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import hmac
import json
import re
import threading
import time
from urllib.parse import quote, urlsplit
from xml.etree import ElementTree

import requests

from .contracts import ProviderError
from .provider_time import fresh_provider_time, parse_provider_time


TOKEN_URL = "https://api.bandwidth.com/api/v1/oauth2/token"
BUILD_URL = "https://api.bandwidth.com/v1/build/accounts/{account}/messages"
MESSAGE_LOG_URL = "https://messaging.bandwidth.com/api/v2/users/{account}/messages"
TRIAL_PREFIX = "Bandwidth Free Trial Message - "
_TRIAL_BODY_UNITS = 160 - len(TRIAL_PREFIX)
_GSM_EXTENSIONS = frozenset(r"^{}\[]~|")
_TRIAL_ASCII = re.compile(r"[\r\n -_a-~]+\Z")
_TRIAL_WORD = re.compile(r"\s+(?P<word>\S+)")
MAX_BYTES = 65536
_ACCOUNT = re.compile(r"[1-9][0-9]{0,19}\Z")
_APPLICATION = re.compile(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\Z")
_PHONE = re.compile(r"\+1[0-9]{10}\Z")
_IDENTIFIER = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")
_OPERATION = re.compile(r"[0-9a-f]{32}\Z")
_CONTENT_TYPE = re.compile(r"application/json(?:;[ \t]*charset=utf-8)?\Z", re.I)
_HTTP_TIME = r"[0-9]{2}:[0-9]{2}:[0-9]{2}"
_HTTP_DATE = re.compile(
    rf"(?:[A-Za-z]{{3}}, [0-9]{{2}} [A-Za-z]{{3}} [0-9]{{4}} {_HTTP_TIME} GMT"
    rf"|[A-Za-z]{{6,9}}, [0-9]{{2}}-[A-Za-z]{{3}}-[0-9]{{2}} {_HTTP_TIME} GMT"
    rf"|[A-Za-z]{{3}} [A-Za-z]{{3}} [ 0-9][0-9] {_HTTP_TIME} [0-9]{{4}})"
)
_MAX_HTTP_DATE = 253402300799  # 9999-12-31T23:59:59Z
_DELIVERY_RECEIPT_EXPIRED = 9902
_MESSAGE_LOG_STATES = {
    "RECEIVED",
    "QUEUED",
    "SENDING",
    "SENT",
    "FAILED",
    "DELIVERED",
    "ACCEPTED",
    "UNDELIVERED",
}
_CORRELATION_HEADERS = (
    "X-Request-Id",
    "X-Bandwidth-Request-Id",
    "X-Amzn-Requestid",
    "X-Correlation-Id",
)
_SUBMISSION_ERROR_TYPES = {
    400: "request-validation",
    401: "unauthorized",
    403: "forbidden",
    415: "unsupported-content-type",
}
_SUBMISSION_ERROR_MAX_BYTES = 4096


def request_correlations(headers):
    """Allow only the provider's bounded, opaque correlation fields."""
    result = {}
    if isinstance(headers, Mapping):
        for name in _CORRELATION_HEADERS:
            key = name.lower()
            value = headers.get(name, headers.get(key))
            if type(value) is str and re.fullmatch(r"[A-Za-z0-9_:\-]{1,128}", value):
                result[key] = value
    return result


def valid_message_id(value):
    return _matches(_IDENTIFIER, value)


def _retry_after(headers):
    value = headers.get("Retry-After", headers.get("retry-after")) if isinstance(headers, Mapping) else None
    if type(value) is not str or len(value) > 64:
        return {}
    value = value.strip(" \t")
    if re.fullmatch(r"[0-9]{1,10}", value):
        return {"retry_delay_seconds": int(value)}
    if _HTTP_DATE.fullmatch(value) is None:
        return {}
    try:
        date = parsedate_to_datetime(value)
        return {"retry_not_before": int(date.replace(tzinfo=timezone.utc).timestamp())}
    except (ValueError, OverflowError, OSError):
        return {}


def valid_retry_deadline(value, observed_at):
    return type(value) in {int, float} and observed_at < value <= _MAX_HTTP_DATE


def delivery_error_code(value, delivery):
    """Keep the bounded native code only for the outcome it describes."""
    if type(value) is not int or not (4000 <= value < 6000 or 9000 <= value < 10000):
        return None
    expected = "uncertain" if value == _DELIVERY_RECEIPT_EXPIRED else "undelivered"
    return value if delivery == expected else None


def final_submission_rejection(status):
    return type(status) is int and 400 <= status < 500 and status not in (408, 429)


def submission_rejection_code(status):
    if not final_submission_rejection(status):
        return None
    return "bandwidth-credit-exhausted" if status == 402 else "bandwidth-rejected"


def submission_error_type(status: int, value: object) -> str | None:
    expected = _SUBMISSION_ERROR_TYPES.get(status)
    return expected if type(value) is str and value == expected else None


def _gsm_units(text):
    return len(text) + sum(c in _GSM_EXTENSIONS for c in text)


def fits_trial_sms(body):
    return (
        type(body) is str
        and 1 <= len(body) <= _TRIAL_BODY_UNITS
        and bool(body.strip())
        and _TRIAL_ASCII.fullmatch(body) is not None
        and _gsm_units(body) <= _TRIAL_BODY_UNITS
    )


def _trial_chunks(text, tokens, widths, capacity, *, wrap_words):
    chunks = []
    first = 0
    while first < len(tokens):
        cut, used, word_break = first, 0, None
        while cut < len(tokens) and used + widths[cut] <= capacity:
            if wrap_words and cut > first and text[cut].isspace() and not text[cut - 1].isspace():
                word_break = cut
            used += widths[cut]
            cut += 1
        if (
            word_break is not None
            and cut < len(tokens)
            and not text[cut].isspace()
            and not text[cut - 1].isspace()
        ):
            # Move the whole word when it fits. Long unbroken values still
            # use available space and split only between encoded characters.
            word = _TRIAL_WORD.match(text, word_break)
            if word is not None:
                if sum(widths[word_break : word.end()]) <= capacity:
                    cut = word_break
                elif sum(widths[word.start("word") : word.end()]) <= capacity:
                    cut = word.start("word")
        chunks.append("".join(tokens[first:cut]))
        first = cut
    return chunks


def bandwidth_sms_parts(text, *, wrap_words=True, literal_ascii=False):
    """Pack a trial body for display, or use reversible escaping for exact reviews."""
    if not isinstance(text, str) or not text:
        raise ValueError("sms-body-required")
    if literal_ascii and text.isprintable() and _TRIAL_ASCII.fullmatch(text):
        tokens = list(text)
    else:
        # The backtick is printable ASCII but unavailable in GSM-7.
        tokens = [r"\u0060" if ord(c) == 0x60 else json.dumps(c, ensure_ascii=True)[1:-1] for c in text]
    widths = [_gsm_units(token) for token in tokens]
    if sum(widths) <= _TRIAL_BODY_UNITS:
        return ["".join(tokens)]
    label_digits = 1
    while True:
        # Reserve room for the largest numeric label at this width.
        capacity = _TRIAL_BODY_UNITS - (2 * label_digits + 4)
        chunks = _trial_chunks(text, tokens, widths, capacity, wrap_words=wrap_words)
        total = len(chunks)
        required_digits = len(str(total))
        if required_digits <= label_digits:
            return [f"({index + 1}/{total}) " + chunk for index, chunk in enumerate(chunks)]
        label_digits = required_digits


def _matches(pattern, value):
    return type(value) is str and pattern.fullmatch(value) is not None


def _unique(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("duplicate-json-field")
        value[key] = item
    return value


def _invalid_constant(_):
    raise ValueError("nonfinite-json-number")


def _json(raw):
    return json.loads(raw.decode("utf-8"), object_pairs_hook=_unique, parse_constant=_invalid_constant)


def _credential_hints(token, account):
    """Summarize the provider's token format for diagnostics only."""
    report: dict[str, bool | None] = {
        "build_account": None,
        "account_listed": None,
        "application_role_hint": None,
        "sms_role_hint": None,
    }
    try:
        _, payload, _ = token.split(".")
        claims = _json(base64.b64decode(payload + "=" * (-len(payload) % 4), altchars=b"-_", validate=True))
    except (ValueError, TypeError, binascii.Error, RecursionError):
        return report
    if type(claims) is not dict:
        return report
    accounts, roles, build = claims.get("accounts"), claims.get("roles"), claims.get("express")
    if type(build) is bool:
        report["build_account"] = build
    if type(accounts) is list and all(type(entry) is str for entry in accounts):
        report["account_listed"] = account in accounts
    if type(roles) is list and all(type(entry) is str for entry in roles):
        normalized = [re.sub(r"[^a-z0-9]", "", role.casefold()) for role in roles]
        report["application_role_hint"] = any(
            "applicationmanagement" in role or "appmanagement" in role for role in normalized
        )
        report["sms_role_hint"] = any("messag" in role or "sms" in role for role in normalized)
    return report


def _provider_xml(raw):
    if b"<!DOCTYPE" in raw or b"<!ENTITY" in raw or b"\x00" in raw:
        raise ValueError("unexpected-provider-xml-declaration")
    return ElementTree.fromstring(raw)


def _xml_text(parent, path):
    fields = parent.findall(path)
    if len(fields) > 1 or (fields and len(fields[0])):
        raise ValueError("ambiguous-provider-xml-field")
    return (fields[0].text or "").strip() if fields else None


def _messaging_product(raw):
    root = _provider_xml(raw)
    records = root.findall("MessagingSettings")
    if root.tag != "MessagingSettingsResponse" or len(records) != 1:
        raise ValueError("provider-messaging-settings-required")
    value = _xml_text(records[0], "Enabled")
    if value not in {"true", "false", "1", "0"}:
        raise ValueError("provider-messaging-enabled-required")
    return {"product_enabled": value in {"true", "1"}}


def _account_http_feature(raw):
    root = _provider_xml(raw)
    records = root.findall("AccountHttpFeature")
    if (
        root.tag != "AccountHttpFeatureResponse"
        or len(records) != 1
        or root.find("ResponseStatus") is not None
    ):
        raise ValueError("provider-account-http-feature-required")
    proxy = _xml_text(records[0], "DefaultProxyPeerId")
    if proxy is not None and not _matches(_ACCOUNT, proxy):
        raise ValueError("invalid-provider-default-http-proxy")
    return {"default_proxy_id_reported": proxy is not None}


def _account_products(raw):
    body = _json(raw)
    products = body.get("products") if type(body) is dict else None
    # The Build API can wrap the array inside a product field.
    if type(products) is dict:
        products = products.get("product")
    if type(products) is not list or any(
        type(row) is not dict or type(row.get("name")) is not str or not row["name"].strip()
        for row in products
    ):
        raise ValueError("provider-product-list-required")
    messaging = [row for row in products if row["name"].casefold() == "messaging"]
    if len(messaging) > 1:
        raise ValueError("ambiguous-provider-messaging-product")
    if not messaging:
        return {"messaging_listed": False, "sms_feature_listed": False, "http_v2_feature_listed": False}
    result = {"messaging_listed": True}
    features = messaging[0].get("features")
    if features is not None:
        if type(features) is not list or any(type(name) is not str or not name.strip() for name in features):
            raise ValueError("invalid-provider-messaging-features")
        normalized = {name.casefold() for name in features}
        result["sms_feature_listed"] = "sms" in normalized
        result["http_v2_feature_listed"] = "httpv2" in normalized
    return result


def _application_peers(raw):
    root = _provider_xml(raw)
    containers = root.findall("AssociatedSipPeers")
    if (
        root.tag != "AssociatedSipPeersResponse"
        or len(containers) != 1
        or root.find("ResponseStatus") is not None
    ):
        raise ValueError("provider-application-peers-required")
    peers = set()
    for row in containers[0]:
        site, peer = _xml_text(row, "SiteId"), _xml_text(row, "PeerId")
        if row.tag != "AssociatedSipPeer" or not (_matches(_ACCOUNT, site) and _matches(_ACCOUNT, peer)):
            raise ValueError("invalid-provider-application-peer")
        peers.add((site, peer))
    return {"peers": peers}


def _location_sms_feature(raw):
    root = _provider_xml(raw)
    settings = root.findall("SipPeerSmsFeature/SipPeerSmsFeatureSettings")
    if (
        root.tag != "SipPeerSmsFeatureResponse"
        or len(settings) != 1
        or root.find("ResponseStatus") is not None
    ):
        raise ValueError("provider-location-sms-settings-required")
    protocol, zone = _xml_text(settings[0], "Protocol"), _xml_text(settings[0], "Zone1")
    report = {}
    if protocol in {"HTTP", "SIP", "SMPP"}:
        report["http_protocol"] = protocol == "HTTP"
    if zone in {"true", "false", "1", "0"}:
        report["zone1_enabled"] = zone in {"true", "1"}
    return report


def _uses_https(callback):
    try:
        route = urlsplit(callback) if type(callback) is str else None
        return bool(route and route.scheme == "https" and route.hostname)
    except ValueError:
        return False


def _callback_key(url):
    if type(url) is not str or any(ord(char) < 33 or ord(char) > 126 for char in url):
        return None
    if any(char in url for char in "\\?#"):
        return None
    try:
        parts = urlsplit(url)
        if (
            parts.scheme == "https"
            and parts.hostname
            and parts.username is None
            and not parts.netloc.endswith(":")
            and parts.port != 0
        ):
            return parts.hostname, parts.port or 443, parts.path
    except ValueError:
        pass
    return None


def valid_callback_origin(url):
    key = _callback_key(url)
    return key is not None and not key[2]


def sms_callback_path(account_id):
    return f"/sms/{account_id}/bandwidth"


def _callback_matches(observed, expected):
    if observed is None:
        return None
    key = _callback_key(expected)
    return key is not None and _callback_key(observed) == key


class BandwidthClient:
    """Fixed-host OAuth transport. Credentials and access tokens remain in memory."""

    def __init__(
        self,
        account,
        client_id,
        client_secret,
        *,
        session=None,
        clock=time.monotonic,
        submission_observer=None,
        before_submission=None,
    ):
        if not _matches(_ACCOUNT, account) or any(
            type(value) is not str or not 1 <= len(value) <= 4096 or "\x00" in value
            for value in (client_id, client_secret)
        ):
            raise ValueError("invalid-bandwidth-credentials")
        if ":" in client_id or any(ord(c) < 32 for c in client_id + client_secret):
            raise ValueError("invalid-bandwidth-credentials")
        self.account = account
        self._client_id, self._client_secret = client_id, client_secret
        self._session = session or requests.Session()
        self._session.trust_env = False
        if session is None:
            self._session.mount("https://", requests.adapters.HTTPAdapter(max_retries=0))
        self._clock = clock
        self._token, self._expires = None, 0
        self._lock = threading.Lock()
        if submission_observer is not None and not callable(submission_observer):
            raise ValueError("invalid-submission-observer")
        self._submission_observer = submission_observer
        self._before_submission = before_submission

    def close(self):
        self._token, self._expires = None, 0
        self._session.close()

    def _observe(self, operation, record):
        # Only this closed, sanitized boundary record reaches durable activity.
        # An observation is not delivery, route verification or execution authority.
        if self._submission_observer is not None and _matches(_OPERATION, operation):
            self._submission_observer(operation, record)

    def _observe_submission_error(self, response, operation, started):
        status = response.status_code
        if self._submission_observer is None or status not in _SUBMISSION_ERROR_TYPES:
            return
        media_type = response.headers.get("Content-Type", response.headers.get("content-type"))
        if not _matches(_CONTENT_TYPE, media_type):
            return
        try:
            raw = bytearray()
            for chunk in response.iter_content(chunk_size=_SUBMISSION_ERROR_MAX_BYTES):
                raw.extend(chunk)
                if len(raw) > _SUBMISSION_ERROR_MAX_BYTES or self._clock() - started > 25:
                    return
            result = _json(bytes(raw))
            reason = submission_error_type(status, result.get("type")) if type(result) is dict else None
            if reason is not None:
                self._observe(
                    operation, {"phase": "submission-error-type", "status": status, "error_type": reason}
                )
        except Exception:
            # The status is already journaled. Failure of optional body evidence
            # must never change the rejection or create a new send attempt.
            return

    def _post(self, url, *, writing=False, operation=None, **kwargs):
        response = None
        started = self._clock()
        try:
            response = self._session.post(url, allow_redirects=False, stream=True, timeout=(5, 15), **kwargs)
            status = response.status_code
            if writing:
                # Persist status/correlation before body parsing or adapter validation.
                headers = getattr(response, "headers", {})
                record = {
                    "phase": "http-response",
                    "status": status,
                    "correlations": request_correlations(headers),
                }
                if status == 429:
                    record.update(_retry_after(headers))
                self._observe(operation, record)
            expected = 202 if writing else 200
            if status != expected:
                if writing and status == 429:
                    raise ProviderError("bandwidth-rate-limited", retryable=True)
                if writing and (rejection := submission_rejection_code(status)):
                    self._observe_submission_error(response, operation, started)
                    raise ProviderError(rejection)
                raise ProviderError(
                    "bandwidth-submission-uncertain" if writing else "bandwidth-token-unavailable",
                    uncertain=writing,
                    retryable=not writing and (status == 429 or status >= 500),
                )
            raw = bytearray()
            for chunk in response.iter_content(chunk_size=4096):
                raw.extend(chunk)
                if len(raw) > MAX_BYTES or self._clock() - started > 25:
                    raise ValueError("provider-response-limit")
            result = _json(bytes(raw))
            if type(result) is not dict:
                raise ValueError("provider-object-required")
            if writing:
                record = {"phase": "response-object", "status": status}
                if _matches(_IDENTIFIER, result.get("id")):
                    record["external_id"] = result["id"]
                if type(result.get("segmentCount")) is int and 0 <= result["segmentCount"] <= 1000:
                    record["segments"] = result["segmentCount"]
                self._observe(operation, record)
            return result
        except ProviderError:
            raise
        except (requests.RequestException, OSError, ValueError, TypeError, RecursionError):
            raise ProviderError(
                "bandwidth-submission-uncertain" if writing else "bandwidth-token-unavailable",
                uncertain=writing,
                retryable=not writing,
            ) from None
        finally:
            if response is not None:
                response.close()

    def _access_token(self):
        with self._lock:
            if self._token and self._clock() < self._expires:
                return self._token
            result = self._post(
                TOKEN_URL,
                auth=(self._client_id, self._client_secret),
                data={"grant_type": "client_credentials"},
                headers={"Accept": "application/json"},
            )
            token, expires = result.get("access_token"), result.get("expires_in")
            if (
                type(token) is not str
                or not re.fullmatch(r"[A-Za-z0-9._~+/-]{1,16384}=*", token)
                or type(result.get("token_type")) is not str
                or result["token_type"].lower() != "bearer"
                or type(expires) is not int
                or not 15 <= expires <= 86400
            ):
                raise ProviderError("bandwidth-token-invalid")
            self._token, self._expires = token, self._clock() + expires - 10
            return token

    def send(self, payload):
        token = self._access_token()
        if self._before_submission is not None:
            self._before_submission(payload["tag"])
        # Never refresh-and-replay a send, even on an authentication failure.
        return self._post(
            BUILD_URL.format(account=self.account),
            writing=True,
            operation=payload.get("tag"),
            headers={"Authorization": "Bearer " + token, "Accept": "application/json"},
            json=payload,
        )

    def _read(self, url, token, *, params=None, accept="application/json", decode=_json):
        """Read one fixed account route. Keep response bodies in process only."""
        started = self._clock()
        result = {}
        try:
            with self._session.get(
                url,
                **({"params": params} if params is not None else {}),
                headers={"Authorization": "Bearer " + token, "Accept": accept},
                timeout=(5, 12),
                stream=True,
                allow_redirects=False,
            ) as response:
                result["http_status"] = response.status_code
                correlations = request_correlations(response.headers)
                if correlations:
                    result["request_id"] = next(iter(correlations.values()))
                if response.status_code != 200:
                    return result, None
                raw = bytearray()
                for chunk in response.iter_content(chunk_size=4096):
                    raw.extend(chunk)
                    if len(raw) > MAX_BYTES or self._clock() - started > 20:
                        raise ValueError("provider-response-limit")
                data = decode(bytes(raw))
                if type(data) is not dict:
                    raise ValueError("provider-object-required")
                return result, data
        except (
            requests.RequestException,
            ValueError,
            TypeError,
            OSError,
            RecursionError,
            ElementTree.ParseError,
        ):
            result["evidence"] = "response-unavailable"
            return result, None

    def _sms_log_metadata(self, record, sender, recipient, direction):
        status, segments = record.get("messageStatus"), record.get("segmentCount")
        if (
            str(record.get("accountId")) != self.account
            or record.get("sourceTn") != sender
            or record.get("destinationTn") != recipient
            or record.get("messageDirection") != direction
            or record.get("messageType") != "sms"
            or type(status) is not str
            or status not in _MESSAGE_LOG_STATES
            or type(segments) is not int
            or not 1 <= segments <= (1 if direction == "OUTBOUND" else 1000)
        ):
            return None
        return {"provider_status": status, "segments": segments}

    def inspect_message(self, message_id, sender, recipient, *, direction, response_observed_at=None):
        """Report exact provider log metadata without changing delivery or approval."""
        if (
            not valid_message_id(message_id)
            or not _matches(_PHONE, sender)
            or not _matches(_PHONE, recipient)
            or direction not in ("INBOUND", "OUTBOUND")
        ):
            raise ValueError("invalid-bandwidth-message-lookup")
        result, data = self._read(
            MESSAGE_LOG_URL.format(account=self.account),
            self._access_token(),
            params={"messageId": message_id},
        )
        report = result | {"evidence": "log-unavailable", "handset_verified": False}
        if data is None:
            return report
        messages, count, page = data.get("messages"), data.get("totalCount"), data.get("pageInfo")
        report["evidence"] = "log-unmatched"
        if type(messages) is not list or type(count) is not int or type(page) is not dict:
            return report
        if page.get("nextPage") or page.get("prevPage"):
            return report
        if count == 0 and not messages:
            return report | {"evidence": "log-empty"}
        if count != 1 or len(messages) != 1 or type(messages[0]) is not dict:
            return report
        record = messages[0]
        metadata = self._sms_log_metadata(record, sender, recipient, direction)
        if record.get("messageId") != message_id or metadata is None:
            return report
        if response_observed_at is not None and not fresh_provider_time(
            parse_provider_time(record.get("receiveTime")), response_observed_at
        ):
            return report | {"evidence": "candidate-log-time-unmatched"}
        return (
            report
            | metadata
            | {
                "evidence": "matched-candidate-log"
                if response_observed_at is not None
                else "matched-provider-log",
            }
        )

    def inspect_probe_window(self, sender, recipient, recorded_at):
        """Inspect a legacy owner probe without an ID to bind any log record."""
        observed = parse_provider_time(recorded_at)
        if (
            not _matches(_PHONE, sender)
            or not _matches(_PHONE, recipient)
            or sender == recipient
            or observed is None
            or not 0 < observed <= time.time()
        ):
            raise ValueError("invalid-bandwidth-probe-window")
        observed = int(observed * 1000) / 1000
        window_start, window_end = (
            datetime.fromtimestamp(bound, timezone.utc)
            .isoformat(timespec="milliseconds")
            .replace("+00:00", "Z")
            for bound in (observed - 5, observed + 60)
        )
        result, data = self._read(
            MESSAGE_LOG_URL.format(account=self.account),
            self._access_token(),
            params={
                "sourceTn": sender,
                "destinationTn": recipient,
                "messageDirection": "OUTBOUND",
                "messageType": "sms",
                "fromDateTime": window_start,
                "toDateTime": window_end,
                "limit": 10,
            },
        )
        report = result | {
            "evidence": "log-unavailable",
            "direction": "OUTBOUND",
            "window_start_utc": window_start,
            "window_end_utc": window_end,
            "acceptance_verified": False,
            "handset_verified": False,
        }
        if data is None:
            return report
        messages, count, page = data.get("messages"), data.get("totalCount"), data.get("pageInfo")
        if (
            type(messages) is not list
            or type(count) is not int
            or type(page) is not dict
            or count != len(messages)
            or count > 10
            or page.get("nextPage")
            or page.get("prevPage")
        ):
            return report | {"evidence": "probe-log-incomplete"}
        report["returned_records"] = count
        if count != 1:
            return report | {"evidence": "log-empty" if count == 0 else "probe-log-ambiguous"}
        record = messages[0]
        report["evidence"] = "log-unmatched"
        if type(record) is not dict or not valid_message_id(record.get("messageId")):
            return report
        metadata = self._sms_log_metadata(record, sender, recipient, "OUTBOUND")
        received = parse_provider_time(record.get("receiveTime"))
        if metadata is None or received is None or not observed - 5 <= received <= observed + 60:
            return report
        return report | {"evidence": "probe-log-candidate", "candidate_status": metadata["provider_status"]}

    def inspect_sms_access(
        self,
        application_id,
        *,
        number=None,
        read_products=False,
        read_http_feature=False,
        expected_callback=None,
    ):
        """Observe account settings and a saved application without submitting SMS."""
        if not _matches(_APPLICATION, application_id):
            raise ValueError("invalid-bandwidth-application")
        if number is not None and not _matches(_PHONE, number):
            raise ValueError("invalid-bandwidth-number")
        token = self._access_token()
        origin = f"https://api.bandwidth.com/api/v2/accounts/{self.account}"
        application, body = self._read(f"{origin}/applications/{application_id}", token)
        if body is not None:
            application["matching_sms_application"] = (
                body.get("applicationId") == application_id and body.get("serviceType") == "Messaging-V2"
            )
            if application["matching_sms_application"]:
                application["inbound_callback_uses_https"] = _uses_https(body.get("inboundCallbackUrl"))
                application["outbound_callback_uses_https"] = _uses_https(body.get("outboundCallbackUrl"))
                if expected_callback is not None:
                    application["inbound_callback_matches_route"] = _callback_matches(
                        body.get("inboundCallbackUrl"), expected_callback
                    )
                    application["outbound_callback_matches_route"] = _callback_matches(
                        body.get("outboundCallbackUrl"), expected_callback
                    )
        settings, product = self._read(
            f"{origin}/products/messaging/settings",
            token,
            accept="application/xml",
            decode=_messaging_product,
        )
        report = {
            "credential_hints": _credential_hints(token, self.account),
            "application": application,
            "messaging_settings": settings | (product or {}),
        }
        if number is not None:
            report.update(self._inspect_sms_route(origin, token, application_id, application, number))
        if read_products:
            catalog, products = self._read(f"{origin}/products", token, decode=_account_products)
            report["account_products"] = catalog | (products or {})
        if read_http_feature:
            http, feature = self._read(
                f"{origin}/products/messaging/features/http",
                token,
                accept="application/xml",
                decode=_account_http_feature,
            )
            report["account_http_feature"] = http | (feature or {})
        return report

    def _inspect_sms_route(self, origin, token, application_id, application, number):
        detail, record = self._read(
            f"https://api.bandwidth.com/api/v2/tns/{quote(number, safe='')}/tndetails",
            token,
        )
        report = {"number_details": detail}
        location = None
        if record is not None:
            detail["number_account_match"] = (
                str(record.get("accountId")) == self.account and record.get("phoneNumber") == number
            )
            if detail["number_account_match"]:
                status = record.get("status")
                if type(status) is str and status.strip():
                    detail["in_service"] = status.casefold() == "inservice"
                settings = record.get("messagingSettings")
                if type(settings) is dict:
                    enabled = settings.get("smsEnabled")
                    if type(enabled) is bool:
                        detail["sms_enabled"] = enabled
                    elif type(enabled) is str and enabled.casefold() in {"true", "false"}:
                        detail["sms_enabled"] = enabled.casefold() == "true"
                    provisioned = settings.get("campaignFullyProvisioned")
                    if type(provisioned) is bool:
                        detail["campaign_fully_provisioned"] = provisioned
                subaccount, peer = record.get("subAccount"), record.get("location")
                if type(subaccount) is dict and type(peer) is dict:
                    candidate = (str(subaccount.get("id")), str(peer.get("locationId")))
                    if all(_matches(_ACCOUNT, item) for item in candidate):
                        location = candidate
        if application.get("matching_sms_application"):
            linked, records = self._read(
                f"{origin}/applications/{application_id}/associatedsippeers",
                token,
                accept="application/xml",
                decode=_application_peers,
            )
            if records is not None:
                peers = records["peers"]
                linked["locations_present"] = bool(peers)
                if location is None and detail.get("http_status") in {403, 404} and len(peers) == 1:
                    site, peer_id = next(iter(peers))
                    scoped, row = self._read(
                        f"{origin}/sites/{site}/sippeers/{peer_id}/tns/{quote(number, safe='')}", token
                    )
                    if row is not None:
                        scoped["number_match"] = row.get("phoneNumber") == number
                        if scoped["number_match"]:
                            location = (site, peer_id)
                            settings = row.get("messagingSettings")
                            if type(settings) is dict and type(settings.get("smsEnabled")) is bool:
                                scoped["sms_enabled"] = settings["smsEnabled"]
                    report["location_number"] = scoped
                if location is not None:
                    linked["number_location_linked"] = location in peers
                    if linked["number_location_linked"]:
                        site, peer_id = location
                        feature, feature_settings = self._read(
                            f"{origin}/sites/{site}/sippeers/{peer_id}/products/messaging/features/sms",
                            token,
                            accept="application/xml",
                            decode=_location_sms_feature,
                        )
                        report["location_sms_feature"] = feature | (feature_settings or {})
            report["application_locations"] = linked
        return report

    def inspect_voice(self, number, *, expected_application=None, expected_callbacks=None):
        """Observe the registered number and its assigned Voice application."""
        if not _matches(_PHONE, number):
            raise ValueError("invalid-bandwidth-number")
        token = self._access_token()
        origin = f"https://api.bandwidth.com/v2/accounts/{self.account}"
        detail, data = self._read(f"{origin}/phoneNumbers/{quote(number, safe='')}/voice", token)
        report = {"number_detail": detail, "number_match": None, "voice_application_attached": None}
        record = data.get("data") if data is not None else None
        if detail.get("http_status") in {403, 404}:
            inventory, data = self._read(f"{origin}/phoneNumbers/voice?limit=100", token)
            report["number_inventory"] = inventory
            rows = data.get("data") if data is not None else None
            if type(rows) is list:
                matches = [row for row in rows if type(row) is dict and row.get("phoneNumber") == number]
                record = matches[0] if len(matches) == 1 else None
        if type(record) is not dict:
            return report
        report["number_match"] = record.get("phoneNumber") == number
        if not report["number_match"]:
            return report
        for label, field in (
            ("inbound_active", "inboundActivated"),
            ("national_outbound_active", "outboundNationalActivated"),
        ):
            status = record.get(field)
            report[label] = status if type(status) is bool else None
        package = record.get("voiceConfigurationPackage")
        if type(package) is not dict or str(package.get("accountId")) != self.account:
            return report
        app_id = package.get("httpVoiceV2ApplicationId")
        if expected_application is not None and "httpVoiceV2ApplicationId" in package:
            report["configured_voice_application_matches"] = app_id == expected_application
        if app_id is None and "httpVoiceV2ApplicationId" in package:
            report["voice_application_attached"] = False
        elif _matches(_APPLICATION, app_id):
            report["voice_application_attached"] = True
            app_read, body = self._read(
                f"https://api.bandwidth.com/api/v2/accounts/{self.account}/applications/{app_id}", token
            )
            report["application_detail"] = app_read
            if body and body.get("applicationId") == app_id and body.get("serviceType") == "Voice-V2":
                report["matching_voice_application"] = True
                callback = body.get("callInitiatedCallbackUrl") or body.get("callbackUrl")
                report["callback_uses_https"] = _uses_https(callback)
                if expected_callbacks is not None and app_id == expected_application:
                    initiate, disconnect = expected_callbacks
                    status_callback = body.get("callStatusCallbackUrl")
                    report["initiate_callback_matches_route"] = _callback_matches(callback, initiate)
                    report["disconnect_callback_matches_route"] = _callback_matches(
                        status_callback, disconnect
                    )
                    report["callbacks_use_post"] = (
                        all(
                            body.get(field, "POST") == "POST"
                            for field in ("callInitiatedMethod", "callStatusMethod")
                        )
                        if callback and status_callback
                        else None
                    )
        return report


class CallbackError(ValueError):
    def __init__(self, *, authentication=False):
        super().__init__("bandwidth-callback-refused")
        self.authentication = authentication


class BandwidthAdapter:
    provider = "bandwidth"
    billing_audit_available = False

    def __init__(
        self,
        account,
        application,
        owner,
        number,
        callback_username,
        callback_password,
        client,
        *,
        acceptance_observer=None,
    ):
        if (
            not _matches(_ACCOUNT, account)
            or not _matches(_APPLICATION, application)
            or not all(_matches(_PHONE, number_) for number_ in (owner, number))
            or owner == number
            or not _matches(_IDENTIFIER, callback_username)
            or type(callback_password) is not str
            or not 32 <= len(callback_password) <= 63
            or not all(33 <= ord(c) <= 126 for c in callback_password)
            or not callable(getattr(client, "send", None))
            or getattr(client, "account", account) != account
            or (acceptance_observer is not None and not callable(acceptance_observer))
        ):
            raise ValueError("invalid-bandwidth-binding")
        self.account, self.application, self.owner, self.number = account, application, owner, number
        self._authorization = (callback_username + ":" + callback_password).encode("ascii")
        self.client = client
        self._acceptance_observer = acceptance_observer

    def close(self):
        close = getattr(self.client, "close", None)
        if callable(close):
            close()

    def _route(self, message, *, inbound):
        source, target = (self.owner, self.number) if inbound else (self.number, self.owner)
        return (
            type(message) is dict
            and message.get("applicationId") == self.application
            and message.get("owner") == self.number
            and message.get("from") == source
            and message.get("to") == [target]
            and message.get("direction") == ("in" if inbound else "out")
            and _matches(_IDENTIFIER, message.get("id"))
            and message.get("accountId", self.account) == self.account
            and message.get("media", []) == []
        )

    def submit(self, *, account, sender, recipient, body, operation):
        if (
            (account, sender, recipient) != (self.account, self.number, self.owner)
            or not fits_trial_sms(body)
            or not _matches(_OPERATION, operation)
        ):
            raise ProviderError("bandwidth-invalid-submission")
        payload = {
            "applicationId": self.application,
            "to": [self.owner],
            "from": self.number,
            "text": body,
            "tag": operation,
        }
        try:
            accepted = self.client.send(payload)
        except ProviderError:
            raise
        except Exception:
            raise ProviderError("bandwidth-submission-uncertain", uncertain=True) from None
        if (
            not self._route(accepted, inbound=False)
            or accepted.get("tag") != operation
            or accepted.get("text") != TRIAL_PREFIX + body
            or type(accepted.get("segmentCount")) is not int
            or accepted["segmentCount"] != 1
        ):
            raise ProviderError("bandwidth-submission-uncertain", uncertain=True)
        if self._acceptance_observer is not None:
            self._acceptance_observer(operation, accepted["id"])
        return accepted["id"]

    def verify_callback(self, environ):
        """Validate a whole batch without state changes. Authentication precedes parsing."""
        auth = environ.get("HTTP_AUTHORIZATION")
        try:
            if type(auth) is not str or len(auth) > 1024:
                raise ValueError()
            scheme, encoded = auth.split(" ", 1)
            if scheme.lower() != "basic":
                raise ValueError()
            decoded = base64.b64decode(encoded, validate=True)
            if not hmac.compare_digest(decoded, self._authorization):
                raise ValueError()
        except (ValueError, binascii.Error):
            raise CallbackError(authentication=True) from None
        length = environ.get("CONTENT_LENGTH", "")
        if (
            environ.get("HTTP_TRANSFER_ENCODING")
            or type(length) is not str
            or not re.fullmatch(r"[1-9][0-9]{0,5}", length)
            or int(length) > MAX_BYTES
        ):
            raise CallbackError()
        try:
            raw = environ["wsgi.input"].read(int(length))
            if len(raw) != int(length):
                raise ValueError()
            batch = _json(raw)
            if type(batch) is not list or not 1 <= len(batch) <= 100:
                raise ValueError()
            return [self._event(item) for item in batch]
        except (KeyError, AttributeError, OSError, ValueError, TypeError, RecursionError):
            raise CallbackError() from None

    def _event(self, event):
        if type(event) is not dict or event.get("accountId", self.account) != self.account:
            raise ValueError()
        kind, message = event.get("type"), event.get("message")
        inbound = kind == "message-received"
        if kind not in {
            "message-received",
            "message-delivered",
            "message-failed",
            "message-sent",
            "message-sending",
        }:
            raise ValueError()
        if (
            not isinstance(message, dict)
            or not self._route(message, inbound=inbound)
            or event.get("to") != (self.number if inbound else self.owner)
        ):
            raise ValueError()
        if inbound:
            body = message.get("text")
            if type(body) is not str or not body.strip() or len(body) > 1600 or "\x00" in body:
                raise ValueError()
            body.encode("utf-8")  # Reject unpaired JSON surrogate escapes before persistence.
            return {
                "kind": "inbound",
                "receipt": message["id"],
                "body": body,
                "created_at": parse_provider_time(message.get("time")),
            }
        if not _matches(_OPERATION, message.get("tag")):
            raise ValueError()
        if kind in {"message-delivered", "message-failed"} and message.get("channel", "SMS") != "SMS":
            raise ValueError()
        if kind == "message-delivered" and (
            type(message.get("segmentCount")) is not int or message["segmentCount"] != 1
        ):
            raise ValueError()
        state = {"message-delivered": "delivered", "message-failed": "failed"}.get(kind, "sent")
        result: dict[str, object] = {
            "kind": "delivery",
            "receipt": message["id"],
            "operation": message["tag"],
            "state": state,
        }
        if (
            kind == "message-sent"
            and type(message.get("segmentCount")) is int
            and message["segmentCount"] == 1
            and message.get("channel", "SMS") == "SMS"
        ):
            result.update(kind="handoff", occurred_at=parse_provider_time(event.get("time")))
        if state == "failed":
            code = event.get("errorCode")
            delivery = "uncertain" if code == _DELIVERY_RECEIPT_EXPIRED else "undelivered"
            code = delivery_error_code(code, delivery)
            if code is not None:
                result["error_code"] = code
                if delivery == "uncertain":
                    result["state"] = delivery
        return result


class BandwidthWebhook:
    """Only this route is public; management and inference remain separate."""

    def __init__(self, adapter, pilot, account_id, *, callback_path=None):
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", account_id):
            raise ValueError("invalid-account-id")
        self.path = callback_path or sms_callback_path(account_id)
        if not re.fullmatch(r"/[A-Za-z0-9_/-]+", self.path):
            raise ValueError("invalid-bandwidth-callback-path")
        self.adapter, self.pilot, self.account_id = adapter, pilot, account_id

    def __call__(self, environ, start_response):
        status = "200 OK"
        if environ.get("PATH_INFO") != self.path or environ.get("QUERY_STRING", ""):
            status = "404 Not Found"
        elif environ.get("REQUEST_METHOD") != "POST":
            status = "405 Method Not Allowed"
        elif not _matches(_CONTENT_TYPE, environ.get("CONTENT_TYPE", "")):
            status = "415 Unsupported Media Type"
        else:
            try:
                events = self.adapter.verify_callback(environ)
                outcome = self.pilot.ingest_bandwidth_events(self.account_id, events)
                allowed = {
                    "accepted",
                    "duplicate",
                    "disabled",
                    "opted-out",
                    "link-proved",
                    "link-ignored",
                    "number-route-proved",
                    "number-verification-ignored",
                    "stale-inbound",
                    "ignored",
                    "held",
                    "reconciled",
                }
                if type(outcome) is list and "refused" in outcome:
                    status = "403 Forbidden"
                elif (
                    type(outcome) is not list
                    or len(outcome) != len(events)
                    or any(type(item) is not str or item not in allowed for item in outcome)
                ):
                    status = "503 Service Unavailable"
            except CallbackError as exc:
                status = "403 Forbidden" if exc.authentication else "400 Bad Request"
            except Exception:
                status = "503 Service Unavailable"
        headers = [("Content-Length", "0"), ("Cache-Control", "no-store")]
        if status == "405 Method Not Allowed":
            headers.append(("Allow", "POST"))
        start_response(status, headers)
        return []
