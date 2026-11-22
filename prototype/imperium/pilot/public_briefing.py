"""Fixed, credential-free public data sources for scheduled briefings."""

import csv
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from email.utils import parsedate_to_datetime
from io import StringIO
import re
import time
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo

import requests

from .store import utc


@dataclass(frozen=True)
class PublicSource:
    category: str
    url: str
    coverage: str
    max_age: int
    content_types: frozenset[str]


SOURCES = {
    "fed_releases": PublicSource(
        "news",
        "https://www.federalreserve.gov/feeds/press_all.xml",
        "Federal Reserve Board press releases in the last 48 hours",
        4 * 3600,
        frozenset({"text/xml", "application/xml", "application/rss+xml"}),
    ),
    "treasury_yields": PublicSource(
        "markets",
        "https://fred.stlouisfed.org/graph/fredgraph.csv",
        "Federal Reserve H.15 daily yields via FRED",
        12 * 3600,
        frozenset({"application/csv", "text/csv", "text/plain"}),
    ),
}
_SERIES = {"DGS2": "2-year Treasury", "DGS10": "10-year Treasury"}
_RELEASE_LINK = re.compile(r"https://www\.federalreserve\.gov/newsevents/pressreleases/[a-z0-9._-]+\.htm")
_PERCENT = re.compile(r"-?[0-9]{1,3}(?:\.[0-9]{1,6})?")
_NEWS_WINDOW = 48 * 3600
_RATE_WINDOW_DAYS = 4


def selected_providers(value):
    if value is None:
        return ()
    if type(value) is not list or any(type(item) is not str or item not in SOURCES for item in value):
        raise ValueError("invalid-briefing-public-sources")
    return tuple(dict.fromkeys(value))


def enabled_providers(preferences, categories):
    try:
        providers = selected_providers(preferences.get("briefing_public_sources"))
    except ValueError:
        return ()
    return tuple(provider for provider in providers if SOURCES[provider].category in categories)


def _timestamp(value):
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() is None:
        raise ValueError("missing-source-time-zone")
    return stamp.timestamp()


def _valid_value(value):
    return isinstance(value, str) and _PERCENT.fullmatch(value) and abs(Decimal(value)) < 100


def _read_text(session, source, params):
    deadline = time.monotonic() + 12
    with session.get(
        source.url, params=params, timeout=(4, 6), allow_redirects=False, stream=True
    ) as response:
        if response.status_code != 200:
            raise ValueError("source-http-error")
        content_type = response.headers.get("Content-Type", "").partition(";")[0].strip().lower()
        if content_type not in source.content_types:
            raise ValueError("invalid-source-content-type")
        payload = bytearray()
        for chunk in response.iter_content(8192):
            if len(payload) + len(chunk) > 512 * 1024 or time.monotonic() > deadline:
                raise ValueError("source-response-limit")
            payload.extend(chunk)
        if time.monotonic() > deadline:
            raise ValueError("source-response-limit")
    return payload.decode("utf-8-sig")


def _news(text, now):
    if "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper() or "\0" in text:
        raise ValueError("invalid-rss")
    root = ET.fromstring(text)
    channels = root.findall("channel")
    if root.tag != "rss" or len(channels) != 1:
        raise ValueError("invalid-rss")
    items = channels[0].findall("item")
    if not items or len(items) > 100:
        raise ValueError("invalid-rss")
    records: dict[str, dict[str, str]] = {}
    for item in items:
        link = item.findtext("link", "").strip()
        subject = " ".join(item.findtext("title", "").split())
        if (
            not _RELEASE_LINK.fullmatch(link)
            or not subject
            or not subject.isprintable()
            or len(subject) > 512
        ):
            continue
        try:
            published = parsedate_to_datetime(item.findtext("pubDate", ""))
            if published.utcoffset() is None:
                continue
            timestamp = published.timestamp()
        except (ValueError, OverflowError, OSError):
            continue
        if timestamp > now:
            continue
        record = {"title": subject, "link": link, "published_at": utc(timestamp)}
        if link in records and records[link] != record:
            raise ValueError("conflicting-rss-item")
        records[link] = record
    if not records:
        raise ValueError("invalid-rss-items")
    recent = [
        record for record in records.values() if now - _timestamp(record["published_at"]) <= _NEWS_WINDOW
    ]
    return sorted(recent, key=lambda record: record["published_at"], reverse=True)[:3]


def _market_day(now):
    return datetime.fromtimestamp(now, ZoneInfo("America/New_York")).date()


def _markets(text, now):
    rows = csv.reader(StringIO(text), strict=True)
    header = next(rows, [])
    if len(header) != 3 or header[0] != "observation_date" or set(header[1:]) != set(_SERIES):
        raise ValueError("invalid-fred-header")
    today = _market_day(now)
    latest: dict[str, tuple[date, str]] = {}
    dates = set()
    for number, row in enumerate(rows, 1):
        if number > 20000 or len(row) != 3:
            raise ValueError("invalid-fred-row")
        day = date.fromisoformat(row[0])
        if day in dates or day.isoformat() != row[0]:
            raise ValueError("invalid-fred-date")
        dates.add(day)
        if not 0 <= (today - day).days <= _RATE_WINDOW_DAYS or day.weekday() >= 5:
            continue
        for series, value in zip(header[1:], row[1:]):
            if value in {"", "."}:
                continue
            if not _valid_value(value):
                raise ValueError("invalid-fred-value")
            if series not in latest or day > latest[series][0]:
                latest[series] = (day, value)
    return [
        {
            "series": series,
            "title": label,
            "percent": latest[series][1],
            "observed_on": latest[series][0].isoformat(),
            "link": "https://fred.stlouisfed.org/series/" + series,
        }
        for series, label in _SERIES.items()
        if series in latest
    ]


def retrieve(provider, clock):
    """Make one bounded GET with no account data or cookies from other clients."""
    source = SOURCES[provider]
    records = []
    status = "unavailable"
    try:
        with requests.Session() as session:
            session.trust_env = False
            payload = _read_text(
                session, source, {"id": "DGS2,DGS10"} if provider == "treasury_yields" else None
            )
        read_at = clock()
        records = _news(payload, read_at) if provider == "fed_releases" else _markets(payload, read_at)
        if provider == "fed_releases" or records:
            status = "ok"
    except (requests.RequestException, ValueError, OverflowError, OSError, csv.Error, ET.ParseError):
        read_at = clock()
    coverage = source.coverage
    if provider == "treasury_yields" and len(records) == 1:
        coverage += "; one maturity unavailable"
    return {
        "category": source.category,
        "provider": provider,
        "source_url": source.url,
        "coverage": coverage,
        "max_age_seconds": source.max_age,
        "retrieved_at": utc(read_at),
        "records": records,
        "status": status,
    }


def current(value, now):
    """Validate age when queued without repeating a network request."""
    provider = value.get("provider")
    source = SOURCES.get(provider) if isinstance(provider, str) else None
    records = value.get("records")
    if (
        source is None
        or value.get("category") != source.category
        or value.get("source_url") != source.url
        or value.get("max_age_seconds") != source.max_age
        or not isinstance(records, list)
        or len(records) > 3
        or any(not isinstance(record, dict) for record in records)
    ):
        return False
    try:
        retrieved = _timestamp(value.get("retrieved_at"))
        if not 0 <= now - retrieved <= source.max_age:
            return False
        status = value.get("status")
        if status == "unavailable":
            return records == []
        if status != "ok":
            return False
        if provider == "fed_releases":
            published = [_timestamp(record.get("published_at")) for record in records]
            return all(now - _NEWS_WINDOW <= timestamp <= retrieved for timestamp in published)
        day = _market_day(now)
        return bool(records) and all(
            _valid_value(record.get("percent"))
            and record.get("series") in _SERIES
            and 0 <= (day - date.fromisoformat(record.get("observed_on"))).days <= _RATE_WINDOW_DAYS
            for record in records
        )
    except (TypeError, ValueError, OverflowError, OSError):
        return False
