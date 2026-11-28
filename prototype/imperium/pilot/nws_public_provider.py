"""NWS public, exact-location, transient forecast read. No account or credentials.

The host must first obtain an explicit public/place-coordinate review. This
adapter is not geolocation, city resolution, weather safety guidance or an
implicit model tool. Nothing here discovers owner location or auto-refreshes.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime
import json
import math
import re
import secrets
import threading
import time

import requests

from .contracts import Evidence, ProviderError
from .google import _unique_json_object, _reject_json_constant

PROVIDER = "nws-public"
FORECAST_GET = "nws.forecast.get"
NAMESPACE = "nws-public-forecast"
RETENTION = "transient-only"
API = "https://api.weather.gov"
OFFICIAL_ORIGIN = "https://api.weather.gov"
SOURCE = "U.S. National Weather Service public 12-hour grid forecast (prediction, not observation or alerts)"
MAX_RESPONSE = 262144
MAX_SECONDS = 25.0
MAX_FORECAST_AGE = 12 * 3600
_POINT = r"-?(?:0|[1-9][0-9]{0,2})(?:\.[0-9]{1,4})?"
_COORD = re.compile(_POINT + r"\Z", re.ASCII)
_UA = re.compile(r"[A-Za-z][A-Za-z0-9._/-]{2,79}\Z", re.ASCII)
_OFFICE = re.compile(r"[A-Z]{3}\Z", re.ASCII)
_CONTEXT = re.compile(r"[a-f0-9]{32}\Z", re.ASCII)
_TIME = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})\Z", re.ASCII)

CAPABILITIES = {
    FORECAST_GET: {
        "description": "Review and read a bounded public NWS 12-hour forecast for exact explicitly supplied public coordinates only. No current observations, alerts, route or safety decision.",
        "mutation": False,
        "scopes": [],
        "parameters": {
            "type": "object",
            "properties": {
                "latitude": {"type": "string", "maxLength": 9, "pattern": "^" + _POINT + "$"},
                "longitude": {"type": "string", "maxLength": 9, "pattern": "^" + _POINT + "$"},
                "periods": {"type": "integer", "minimum": 1, "maximum": 4},
            },
            "required": ["latitude", "longitude", "periods"],
            "additionalProperties": False,
        },
    }
}


def _finite(value):
    return type(value) in (int, float) and abs(value) <= 253402300799 and math.isfinite(value)


def _coord(value, limit):
    if type(value) is not str or not _COORD.fullmatch(value):
        raise ProviderError("invalid-arguments")
    try:
        decimal = Decimal(value)
        if abs(decimal) > limit:
            raise ValueError()
        canonical = format(decimal.normalize(), "f") if decimal else "0"
        return canonical
    except (InvalidOperation, ValueError):
        raise ProviderError("invalid-arguments") from None


def canonical_arguments(operation, args):
    if (
        operation != FORECAST_GET
        or type(args) is not dict
        or set(args) != {"latitude", "longitude", "periods"}
    ):
        raise ProviderError("invalid-arguments")
    if type(args["periods"]) is not int or not 1 <= args["periods"] <= 4:
        raise ProviderError("invalid-arguments")
    return {
        "latitude": _coord(args["latitude"], 90),
        "longitude": _coord(args["longitude"], 180),
        "periods": args["periods"],
    }


def validate_user_agent(value):
    # A fixed nonpersonal app identifier; no email, device/contact/IP/owner data.
    if type(value) is not str or not _UA.fullmatch(value):
        raise ProviderError("nws-app-user-agent-required")
    return value


@dataclass(frozen=True)
class PublicForecastAdmission:
    """Trusted host's exact reviewed coordinate and local context, RAM only.

    Not a provider account/connection or an authority inferred from text. The
    host creates it after an explicit public-location and transmission review.
    Host auth must remain current through `authorized` at every boundary.
    """

    session_id: str = field(repr=False)
    scope: int
    generation: int
    latitude: str = field(repr=False)
    longitude: str = field(repr=False)
    periods: int
    deadline: float
    review_id: str = field(default_factory=lambda: secrets.token_hex(16), init=False, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False, compare=False)
    _used: bool = field(default=False, init=False, repr=False, compare=False)

    def __post_init__(self):
        if (
            type(self.session_id) is not str
            or not _CONTEXT.fullmatch(self.session_id)
            or type(self.scope) is not int
            or self.scope < 0
            or type(self.generation) is not int
            or self.generation < 0
            or not _finite(self.deadline)
            or self.deadline <= 0
            or self.args != canonical_arguments(FORECAST_GET, self.args)
        ):
            raise ProviderError("nws-public-location-review-required")

    def claim(self):
        with self._lock:
            if self._used:
                raise ProviderError("nws-review-consumed")
            object.__setattr__(self, "_used", True)

    @property
    def args(self):
        return {"latitude": self.latitude, "longitude": self.longitude, "periods": self.periods}


def admit(session_id, scope, generation, args, *, public_location_reviewed, now):
    if (
        public_location_reviewed is not True
        or type(session_id) is not str
        or not _CONTEXT.fullmatch(session_id)
        or type(scope) is not int
        or scope < 0
        or type(generation) is not int
        or generation < 0
        or not _finite(now)
        or now < 0
    ):
        raise ProviderError("nws-public-location-review-required")
    selected = canonical_arguments(FORECAST_GET, args)
    return PublicForecastAdmission(session_id, scope, generation, **selected, deadline=now + 120.0)


class NwsRateGate:
    """Local host process quota, not a claim of NWS's unpublished limit.

    Share one gate across admitted reads. No queue, retry or background cache.
    """

    def __init__(self, *, monotonic=time.monotonic, wall_clock=time.time):
        self._clock = monotonic
        self._wall = wall_clock
        self._next = 0.0
        self._inflight = False
        self._lock = threading.Lock()

    def reserve(self):
        with self._lock:
            now = self._clock()
            if self._inflight or not _finite(now) or now < self._next:
                raise ProviderError("nws-local-rate-limited")
            self._next = now + 5.0
            self._inflight = True

    def release(self):
        with self._lock:
            self._inflight = False

    def throttled(self, retry_after):
        # Cool down at least a minute after remote rate-limit; no automatic
        # retry even if the provider omitted or gave an invalid backoff.
        if isinstance(retry_after, str) and re.fullmatch(r"[0-9]{1,8}", retry_after):
            seconds = int(retry_after)
        else:
            try:
                seconds = max(60, math.ceil(_http_date(retry_after) - self._wall()))
            except (ProviderError, ValueError, TypeError, OverflowError):
                seconds = 60
        with self._lock:
            now = self._clock()
            if _finite(now):
                self._next = max(self._next, now + max(60, min(86400, seconds)))


def _time(value):
    if type(value) is not str or not _TIME.fullmatch(value):
        raise ProviderError("nws-response-invalid")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        offset = parsed.utcoffset()
        if offset is None or abs(offset.total_seconds()) > 14 * 3600:
            raise ValueError()
        return parsed.timestamp()
    except (ValueError, OverflowError, OSError):
        raise ProviderError("nws-response-invalid") from None


def _iso(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat()


def _http_date(value):
    try:
        parsed = parsedate_to_datetime(value)
        if parsed.utcoffset() is None:
            raise ValueError()
        return parsed.timestamp()
    except (ValueError, TypeError, AttributeError, OverflowError, OSError):
        raise ProviderError("nws-freshness-unavailable") from None


def _cache_expiry(headers, now):
    # Respect the shorter stated lifetime and Age. Never infer freshness
    # from HTTP 200 or retain/cache forecast payloads.
    date = _http_date(headers.get("Date"))
    if date > now + 5:
        raise ProviderError("nws-freshness-unavailable")
    age = headers.get("Age", "0")
    if type(age) is not str or not re.fullmatch(r"[0-9]{1,9}", age):
        raise ProviderError("nws-freshness-unavailable")
    directive = headers.get("Cache-Control", "")
    if type(directive) is not str or len(directive) > 1024:
        raise ProviderError("nws-freshness-unavailable")
    directives = [item.strip().lower() for item in directive.split(",") if item.strip()]
    if any(item.split("=", 1)[0].strip() in {"no-cache", "no-store"} for item in directives):
        raise ProviderError("nws-freshness-unavailable")
    max_ages = [item for item in directives if item.split("=", 1)[0].strip() == "max-age"]
    if len(max_ages) > 1 or max_ages and not re.fullmatch(r"max-age=[0-9]{1,8}", max_ages[0]):
        raise ProviderError("nws-freshness-unavailable")
    age_seconds = max(float(int(age)), max(0.0, now - date))
    expiries = []
    if max_ages:
        expiries.append(now + int(max_ages[0].split("=")[1]) - age_seconds)
    if headers.get("Expires") is not None:
        expiries.append(now + _http_date(headers["Expires"]) - date - age_seconds)
    if not expiries or min(expiries) <= now:
        raise ProviderError("nws-forecast-stale")
    return min(expiries)


def _same_coordinate(value, literal):
    # JSON's binary-float representation may differ by one ULP from the
    # requested decimal. This is not a rounding/geocoding tolerance.
    target = float(Decimal(literal))
    return _finite(value) and abs(value - target) <= 2 * math.ulp(target)


def _mapping(value, selected):
    if type(value) is not dict or value.get("type") != "Feature" or type(value.get("properties")) is not dict:
        raise ProviderError("nws-response-invalid")
    geometry, props = value.get("geometry"), value["properties"]
    if (
        type(geometry) is not dict
        or geometry.get("type") != "Point"
        or type(geometry.get("coordinates")) is not list
        or len(geometry["coordinates"]) != 2
    ):
        raise ProviderError("nws-point-mismatch")
    lon, lat = geometry["coordinates"]
    if not _same_coordinate(lon, selected["longitude"]) or not _same_coordinate(lat, selected["latitude"]):
        raise ProviderError("nws-point-mismatch")
    office, x, y = props.get("gridId"), props.get("gridX"), props.get("gridY")
    if (
        type(office) is not str
        or not _OFFICE.fullmatch(office)
        or type(x) is not int
        or type(y) is not int
        or not 0 <= x <= 10000
        or not 0 <= y <= 10000
    ):
        raise ProviderError("nws-response-invalid")
    path = f"/gridpoints/{office}/{x},{y}/forecast"
    if props.get("forecast") != OFFICIAL_ORIGIN + path:
        raise ProviderError("nws-grid-link-mismatch")
    return path


def _text(value, maximum):
    if (
        type(value) is not str
        or not 1 <= len(value) <= maximum
        or any(ord(c) < 32 or ord(c) == 127 for c in value)
    ):
        raise ProviderError("nws-response-invalid")
    try:
        value.encode("utf-8")
    except UnicodeError:
        raise ProviderError("nws-response-invalid") from None
    return value


def _forecast(value, path, selected, now):
    if type(value) is not dict or value.get("type") != "Feature" or type(value.get("properties")) is not dict:
        raise ProviderError("nws-response-invalid")
    # NWS forecast `@id` isn't guaranteed; validate if present, never follow.
    if value.get("id") not in (
        None,
        OFFICIAL_ORIGIN + path,
    ):
        raise ProviderError("nws-grid-mismatch")
    props = value["properties"]
    generated, updated = _time(props.get("generatedAt")), _time(props.get("updateTime"))
    if not now - MAX_FORECAST_AGE <= updated <= generated <= now + 5 or props.get("units") != "us":
        raise ProviderError("nws-forecast-stale")
    source = props.get("periods")
    if type(source) is not list or not 1 <= len(source) <= 16:
        raise ProviderError("nws-response-invalid")
    result: list[dict] = []
    previous_end = None
    previous_number = None
    for item in source:
        if type(item) is not dict:
            raise ProviderError("nws-response-invalid")
        number = item.get("number")
        start, end = _time(item.get("startTime")), _time(item.get("endTime"))
        if (
            type(number) is not int
            or not 1 <= number <= 16
            or previous_number is not None
            and number != previous_number + 1
            or previous_end is not None
            and start != previous_end
            or not start < end <= start + 25 * 3600
            or end <= now
            or start > now + 8 * 86400
        ):
            raise ProviderError("nws-period-coverage-invalid")
        previous_end, previous_number = end, number
        if len(result) < selected["periods"]:
            temp, unit = item.get("temperature"), item.get("temperatureUnit")
            if (
                type(temp) is not int
                or not -160 <= temp <= 160
                or unit not in ("F", "C")
                or type(item.get("isDaytime")) is not bool
            ):
                raise ProviderError("nws-response-invalid")
            result.append(
                {
                    "name": _text(item.get("name"), 100),
                    "start": item["startTime"],
                    "end": item["endTime"],
                    "is_daytime": item["isDaytime"],
                    "temperature": temp,
                    "temperature_unit": unit,
                    "short_forecast": _text(item.get("shortForecast"), 512),
                }
            )
    if _time(result[0]["start"]) > now + 13 * 3600:
        raise ProviderError("nws-period-coverage-invalid")
    return {
        "generated_at": props["generatedAt"],
        "updated_at": props["updateTime"],
        "periods": result,
        "requested_periods": selected["periods"],
        "returned_periods": len(result),
        "omitted_periods": max(0, len(source) - len(result)),
        "source_periods": len(source),
        "requested_count_available": len(result) == selected["periods"],
    }


class NwsForecastConnector:
    """One host-reviewed, one-use read. Requires a shared process rate gate."""

    def __init__(self, admission, user_agent, rate_gate, *, clock=time.time, monotonic=time.monotonic):
        if type(admission) is not PublicForecastAdmission or type(rate_gate) is not NwsRateGate:
            raise ProviderError("nws-public-location-review-required")
        self._admission, self._user_agent, self._gate = admission, validate_user_agent(user_agent), rate_gate
        self._clock, self._monotonic = clock, monotonic
        self._lock = threading.Lock()
        self._used = self._closed = False
        self._last_mono = None

    def close(self):
        self._closed = True

    def _checkpoint(self, authorized, end):
        now = self._monotonic()
        try:
            allowed = not self._closed and authorized() is True
        except Exception:
            allowed = False
        if not allowed:
            raise ProviderError("permission-revoked")
        if (
            not _finite(now)
            or now < self._admission.deadline - 120.0
            or now >= min(end, self._admission.deadline)
            or (self._last_mono is not None and now < self._last_mono)
        ):
            raise ProviderError("nws-read-deadline")
        self._last_mono = now
        return min(end, self._admission.deadline) - now

    def _get(self, session, path, authorized, end):
        remaining = self._checkpoint(authorized, end)
        response = None
        try:
            response = session.get(
                API + path,
                headers={
                    "User-Agent": self._user_agent,
                    "Accept": "application/geo+json",
                    "Accept-Encoding": "identity",
                },
                timeout=(min(5.0, remaining), min(10.0, remaining)),
                stream=True,
                allow_redirects=False,
            )
            if response.status_code == 429:
                self._gate.throttled(response.headers.get("Retry-After"))
                raise ProviderError("nws-rate-limited")
            if response.status_code != 200:
                raise ProviderError(
                    "nws-location-unavailable" if response.status_code == 404 else "nws-http-error"
                )
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/geo+json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("nws-response-invalid")
            size, chunks = 0, []
            for chunk in response.iter_content(16384):
                self._checkpoint(authorized, end)
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("nws-response-too-large")
                chunks.append(chunk)
            now = self._clock()
            if not _finite(now):
                raise ProviderError("nws-freshness-unavailable")
            expiry = _cache_expiry(response.headers, now)
            value = json.loads(
                b"".join(chunks), object_pairs_hook=_unique_json_object, parse_constant=_reject_json_constant
            )
            self._checkpoint(authorized, end)
            return value, expiry
        except ProviderError:
            raise
        except (requests.RequestException, ValueError, UnicodeError, OverflowError):
            raise ProviderError("nws-response-unavailable") from None
        finally:
            if response is not None:
                response.close()

    def execute(self, operation, args, operation_id, authorized):
        selected = canonical_arguments(operation, args)
        with self._lock:
            if self._used or self._closed:
                raise ProviderError("nws-review-consumed")
            self._used = True
        # The host-reviewed slot itself is one-use even across connector instances.
        self._admission.claim()
        # Consume before possible network I/O; no implicit retry.
        if selected != self._admission.args:
            raise ProviderError("nws-location-not-reviewed")
        end = self._monotonic() + MAX_SECONDS
        self._checkpoint(authorized, end)
        self._gate.reserve()
        try:
            with requests.Session() as session:
                session.trust_env = False
                session.auth = None
                session.verify = True
                session.cert = None
                session.proxies.clear()
                points, point_expiry = self._get(
                    session, f"/points/{selected['latitude']},{selected['longitude']}", authorized, end
                )
                path = _mapping(points, selected)
                session.cookies.clear()
                source, forecast_expiry = self._get(session, path, authorized, end)
                now = self._clock()
                if not _finite(now):
                    raise ProviderError("nws-freshness-unavailable")
                forecast = _forecast(source, path, selected, now)
                expiry = min(
                    point_expiry,
                    forecast_expiry,
                    _time(forecast["periods"][0]["end"]),
                    _time(forecast["updated_at"]) + MAX_FORECAST_AGE,
                )
                self._checkpoint(authorized, end)
                if not _finite(now) or expiry <= now:
                    raise ProviderError("nws-forecast-stale")
        finally:
            self._gate.release()
        return Evidence(
            PROVIDER,
            FORECAST_GET,
            None,
            _iso(now),
            {
                "source": SOURCE,
                "metadata_retention": RETENTION,
                "untrusted_content": True,
                "public_location_reviewed": True,
                "review_id": self._admission.review_id,
                "scope": self._admission.scope,
                "generation": self._admission.generation,
                "latitude": selected["latitude"],
                "longitude": selected["longitude"],
                "forecast": forecast,
                "fresh_until": _iso(expiry),
                "observations_retrieved": False,
                "alerts_retrieved": False,
                "safety_authority": False,
            },
        )


def _validated_evidence(operation, args, evidence):
    selected = canonical_arguments(operation, args)
    if type(evidence) is dict:
        if set(evidence) != {"provider", "operation", "external_id", "retrieved_at", "data", "verified"}:
            raise ValueError()
        evidence = Evidence(**evidence)
    if (
        type(evidence) is not Evidence
        or evidence.provider != PROVIDER
        or evidence.operation != FORECAST_GET
        or evidence.external_id is not None
        or evidence.verified is not True
    ):
        raise ValueError()
    data = evidence.data
    required = {
        "source",
        "metadata_retention",
        "untrusted_content",
        "public_location_reviewed",
        "review_id",
        "scope",
        "generation",
        "latitude",
        "longitude",
        "forecast",
        "fresh_until",
        "observations_retrieved",
        "alerts_retrieved",
        "safety_authority",
    }
    if (
        type(data) is not dict
        or not required <= set(data)
        or set(data) - required - {"task_epoch"}
        or "task_epoch" in data
        and (type(data["task_epoch"]) is not int or data["task_epoch"] < 0)
        or data["source"] != SOURCE
        or data["metadata_retention"] != RETENTION
        or data["untrusted_content"] is not True
        or data["public_location_reviewed"] is not True
        or type(data["review_id"]) is not str
        or not _CONTEXT.fullmatch(data["review_id"])
        or type(data["scope"]) is not int
        or data["scope"] < 0
        or type(data["generation"]) is not int
        or data["generation"] < 0
        or data["latitude"] != selected["latitude"]
        or data["longitude"] != selected["longitude"]
        or any(
            data[key] is not False
            for key in ("observations_retrieved", "alerts_retrieved", "safety_authority")
        )
    ):
        raise ValueError()
    now, expires = _time(evidence.retrieved_at), _time(data["fresh_until"])
    forecast = data["forecast"]
    if (
        type(forecast) is not dict
        or set(forecast)
        != {
            "generated_at",
            "updated_at",
            "periods",
            "requested_periods",
            "returned_periods",
            "omitted_periods",
            "source_periods",
            "requested_count_available",
        }
        or not all(
            type(forecast[key]) is int
            for key in ("requested_periods", "returned_periods", "omitted_periods", "source_periods")
        )
        or forecast["requested_periods"] != selected["periods"]
        or type(forecast["periods"]) is not list
        or not 1 <= len(forecast["periods"]) == forecast["returned_periods"] <= selected["periods"]
        or not forecast["returned_periods"] <= forecast["source_periods"] <= 16
        or forecast["omitted_periods"] != forecast["source_periods"] - forecast["returned_periods"]
        or forecast["returned_periods"] != min(selected["periods"], forecast["source_periods"])
        or type(forecast["requested_count_available"]) is not bool
        or forecast["requested_count_available"] != (forecast["returned_periods"] == selected["periods"])
    ):
        raise ValueError()
    generated, updated = _time(forecast["generated_at"]), _time(forecast["updated_at"])
    if (
        not now - MAX_FORECAST_AGE <= updated <= generated <= now + 5
        or not now < expires <= updated + MAX_FORECAST_AGE
    ):
        raise ValueError()
    previous = None
    for item in forecast["periods"]:
        if (
            type(item) is not dict
            or set(item)
            != {"name", "start", "end", "is_daytime", "temperature", "temperature_unit", "short_forecast"}
            or type(item["is_daytime"]) is not bool
            or type(item["temperature"]) is not int
            or not -160 <= item["temperature"] <= 160
            or item["temperature_unit"] not in ("F", "C")
        ):
            raise ValueError()
        _text(item["name"], 100)
        _text(item["short_forecast"], 512)
        start, end = _time(item["start"]), _time(item["end"])
        if (
            not start < end <= start + 25 * 3600
            or end <= now
            or start > now + 8 * 86400
            or (previous is not None and start != previous)
        ):
            raise ValueError()
        if previous is None and (start > now + 13 * 3600 or expires > end):
            raise ValueError()
        previous = end
    return evidence


def transient_display(operation, args, evidence, *, now=None):
    try:
        checked = _validated_evidence(operation, args, evidence)
        now = time.time() if now is None else now
        if not _finite(now) or not _time(checked.retrieved_at) - 5 <= now < _time(
            checked.data["fresh_until"]
        ):
            return None
        return json.loads(
            json.dumps(
                {
                    "metadata_retention": RETENTION,
                    "source": SOURCE,
                    "latitude": checked.data["latitude"],
                    "longitude": checked.data["longitude"],
                    "forecast": checked.data["forecast"],
                    "retrieved_at": checked.retrieved_at,
                    "fresh_until": checked.data["fresh_until"],
                    "observations_retrieved": False,
                    "alerts_retrieved": False,
                    "safety_authority": False,
                },
                ensure_ascii=True,
            )
        )
    except (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return None


def durable_audit_receipt(operation, args, evidence):
    try:
        checked = _validated_evidence(operation, args, evidence)
        return {
            "provider": PROVIDER,
            "operation": FORECAST_GET,
            "verified": True,
            "retrieved_at": checked.retrieved_at,
            "provider_metadata_persisted": False,
        }
    except (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return None


def render_nws_receipt(operation, args, evidence, *, profile="friend"):
    if durable_audit_receipt(operation, args, evidence) is not None:
        return "I retrieved an NWS forecast for those reviewed public coordinates. The temporary view contains the forecast, not observed conditions or alerts."
    return None
