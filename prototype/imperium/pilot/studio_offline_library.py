"""Exact installed public offline educational packs and metadata-only bookmarks."""

from datetime import datetime, timedelta, timezone
from hashlib import sha256
import re
import secrets

from . import offline_geography as geography_query
from . import offline_geography_pack as geography
from . import offline_science_reference as science
from .offline_owner import runtime_current
from .store import encode, utc
from .studio_reference_shelf import _eligible, _ERRORS, _time, _literal

VERSION = "studio-offline-library-v1"
MAX_BOOKMARKS = 24
SCHEMA = """
CREATE TABLE IF NOT EXISTS studio_offline_bookmarks (
 account_id TEXT NOT NULL REFERENCES accounts(id), id TEXT NOT NULL,
 pack TEXT NOT NULL CHECK(pack IN ('geography','science')), topic TEXT NOT NULL,
 version TEXT NOT NULL, label TEXT NOT NULL, record_digest TEXT NOT NULL,
 saved REAL NOT NULL, PRIMARY KEY(account_id,id), UNIQUE(account_id,pack,topic)
);
"""
_HEX = {n: re.compile(rf"[0-9a-f]{{{n}}}\Z") for n in (24, 32, 64)}
_SLUG = re.compile(r"[a-z0-9-]{1,64}\Z")


def _hex(n, v):
    return type(v) is str and _HEX[n].fullmatch(v) is not None


def _slug(v):
    return type(v) is str and _SLUG.fullmatch(v) is not None


def _digest(values):
    return sha256(encode(values).encode()).hexdigest()


def _pack(key, module, values, now, fresh):
    checked = datetime.fromtimestamp(now, timezone.utc).date()
    review = module.REVIEWED_ON
    expires = review + timedelta(days=module.MAX_REVIEW_AGE_DAYS)
    status = (
        "within-review-window"
        if fresh(utc(now))
        else "clock-before-review"
        if checked < review
        else "review-expired"
        if checked > expires
        else "unverified"
    )
    rows, topics = {}, []
    for ident, label, region, facts in values:
        if (
            not _slug(ident)
            or ident in rows
            or not _literal(label, 100)
            or region is not None
            and not _literal(region, 100)
            or not 1 <= len(facts) <= 4
        ):
            raise ValueError("invalid-offline-library-topic")
        items = []
        for fact in facts:
            source = module.SOURCES[fact.source]
            if (
                source.reviewed_on != review
                or not source.url.startswith("https://")
                or not all(
                    _literal(v, 1000)
                    for v in (
                        fact.subject,
                        fact.predicate,
                        fact.value,
                        fact.source,
                        source.publisher,
                        source.title,
                        source.url,
                    )
                )
            ):
                raise ValueError("invalid-offline-library-source")
            items.append(
                {
                    "subject": fact.subject,
                    "predicate": fact.predicate,
                    "value": fact.value,
                    "source_id": fact.source,
                    "publisher": source.publisher,
                    "source_title": source.title,
                    "url": source.url,
                    "reviewed_on": source.reviewed_on.isoformat(),
                }
            )
        topic = {
            "topic": ident,
            "label": label,
            "region": region,
            "fact_count": len(items),
            "digest": _digest(
                [VERSION, key, module.VERSION, review.isoformat(), ident, label, region, items]
            ),
        }
        topics.append(topic)
        rows[ident] = {**topic, "facts": items if status == "within-review-window" else []}
    pack = {
        "pack": key,
        "version": module.VERSION,
        "reviewed_on": review.isoformat(),
        "valid_through": expires.isoformat(),
        "freshness": status,
        "topics": topics,
    }
    return pack, rows


def catalog(now):
    if not _time(now):
        raise ValueError("offline-library-clock-unverified")
    g, gr = _pack(
        "geography",
        geography,
        ((name, record.country, record.region, record.facts) for name, record in geography.RECORDS.items()),
        now,
        geography_query._fresh,
    )
    s, sr = _pack(
        "science",
        science,
        ((topic.label.lower().replace(" ", "-"), topic.label, None, topic.facts) for topic in science.TOPICS),
        now,
        science._fresh,
    )
    return {"geography": g, "science": s}, {"geography": gr, "science": sr}


def _bookmarks(db, account, packs, records):
    rows = db.execute(
        "SELECT * FROM studio_offline_bookmarks WHERE account_id=? ORDER BY saved DESC,id LIMIT ?",
        (account, MAX_BOOKMARKS + 1),
    ).fetchall()
    if len(rows) > MAX_BOOKMARKS:
        raise ValueError("offline-library-bookmark-overflow")
    result = []
    for row in rows:
        if not (
            _hex(32, row["id"])
            and _hex(64, row["record_digest"])
            and row["pack"] in packs
            and _slug(row["topic"])
            and _literal(row["version"], 100)
            and _literal(row["label"], 100)
            and _time(row["saved"])
        ):
            raise ValueError("invalid-offline-library-bookmark")
        p = packs[row["pack"]]
        record = records[row["pack"]].get(row["topic"])
        status = (
            "changed"
            if record is None or p["version"] != row["version"] or record["digest"] != row["record_digest"]
            else "current"
            if p["freshness"] == "within-review-window"
            else "stale"
        )
        result.append(
            {
                "id": row["id"],
                "digest": _digest(
                    [
                        VERSION,
                        account,
                        row["id"],
                        row["pack"],
                        row["topic"],
                        row["version"],
                        row["record_digest"],
                        row["label"],
                        row["saved"],
                    ]
                ),
                "pack": row["pack"],
                "topic": row["topic"],
                "version": row["version"],
                "label": row["label"],
                "record_digest": row["record_digest"],
                "saved_at": utc(row["saved"]),
                "status": status,
            }
        )
    return result


def selection(session, frame, result):
    if (
        result.get("status") != "inspected"
        or result.get("freshness") != "within-review-window"
        or not result.get("record", {}).get("facts")
    ):
        return None
    return {
        "session": session.id,
        "scope": frame["scope"],
        "generation": frame["generation"],
        "request": frame["request"],
        "pack": frame["pack"],
        "topic": frame["topic"],
        "digest": frame["digest"],
        "expires": session.store.clock() + 90,
    }


def execute(session, frame, selected=None):
    denied = {"status": "unavailable"}
    if type(frame) is not dict or not session.owner_offline or not runtime_current(session.pilot):
        return denied
    operation = frame.get("operation")
    fields = {
        "index": set(),
        "inspect": {"pack", "topic", "digest"},
        "bookmark": {"pack", "topic", "digest", "selected_request"},
        "remove": {"id", "digest"},
    }
    if (
        type(operation) is not str
        or operation not in fields
        or set(frame) != {"type", "operation", "request", "scope", "generation"} | fields[operation]
        or frame["type"] != "studio-offline-library"
        or not _hex(24, frame["request"])
        or ("digest" in frame and not _hex(64, frame["digest"]))
        or ("pack" in frame and (frame["pack"] not in ("geography", "science") or not _slug(frame["topic"])))
        or (operation == "remove" and not _hex(32, frame["id"]))
        or (operation == "bookmark" and not _hex(24, frame["selected_request"]))
    ):
        return denied
    try:
        with session.lock, session.store.db(timeout=0.05) as db:
            db.execute("BEGIN IMMEDIATE" if operation in ("bookmark", "remove") else "BEGIN")
            now = session.store.clock()
            if not _eligible(session, frame["scope"], frame["generation"], db, now):
                return denied
            packs, records = catalog(now)
            account = session.account_id
            base = {"version": VERSION, "checked_at": utc(now)}
            saved = _bookmarks(db, account, packs, records)
            if operation == "index":
                return {**base, "status": "index", "packs": list(packs.values()), "bookmarks": saved}
            if operation == "remove":
                match = next(
                    (b for b in saved if b["id"] == frame["id"] and b["digest"] == frame["digest"]), None
                )
                if match is None:
                    return {"status": "changed"}
                db.execute("PRAGMA secure_delete=ON")
                db.execute(
                    "DELETE FROM studio_offline_bookmarks WHERE account_id=? AND id=?", (account, match["id"])
                )
                return {**base, "status": "removed", "id": match["id"], "digest": match["digest"]}
            p = packs[frame["pack"]]
            row = records[frame["pack"]].get(frame["topic"])
            if row is None or row["digest"] != frame["digest"]:
                return {"status": "changed"}
            if operation == "inspect":
                return {
                    **base,
                    "status": "inspected",
                    "pack": p["pack"],
                    "pack_version": p["version"],
                    "freshness": p["freshness"],
                    "reviewed_on": p["reviewed_on"],
                    "valid_through": p["valid_through"],
                    "record": row,
                }
            if (
                p["freshness"] != "within-review-window"
                or type(selected) is not dict
                or selected.get("session") != session.id
                or selected.get("scope") != frame["scope"]
                or selected.get("generation") != frame["generation"]
                or selected.get("request") != frame["selected_request"]
                or selected.get("pack") != frame["pack"]
                or selected.get("topic") != frame["topic"]
                or selected.get("digest") != frame["digest"]
                or selected.get("expires", 0) <= now
            ):
                return denied
            if any(b["pack"] == p["pack"] and b["topic"] == row["topic"] for b in saved):
                return {"status": "changed"}
            if len(saved) >= MAX_BOOKMARKS:
                return {"status": "full"}
            ident = secrets.token_hex(16)
            db.execute(
                "INSERT INTO studio_offline_bookmarks VALUES(?,?,?,?,?,?,?,?)",
                (account, ident, p["pack"], row["topic"], p["version"], row["label"], row["digest"], now),
            )
            bookmarked = next(b for b in _bookmarks(db, account, packs, records) if b["id"] == ident)
            return {**base, "status": "bookmarked", "bookmark": bookmarked}
    except _ERRORS:
        return denied
