"""Exact owner-local future daily briefing time revision, preserving schedule identity."""

from datetime import datetime
from zoneinfo import ZoneInfo
import json
import math
import re
from .contracts import ProviderError
from .policy import next_occurrence, contact_decision
from .store import encode, _action_digest
from .privacy import blocked
from .presence import private_action
from .studio_briefing_controls import _account, _page, _target, PROOF_LIFETIME
from .studio_calendar_offer import _ERRORS, _ID, _DIGEST, _match, _hash

VERSION = "studio-briefing-time-v1"
_CLOCK = re.compile(r"(?:[01]\d|2[0-3]):[0-5]\d\Z")
_SCHEMA = """CREATE TABLE IF NOT EXISTS studio_briefing_time_revisions(
 schedule_id TEXT NOT NULL REFERENCES schedules(id) ON DELETE CASCADE,account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
 revision INTEGER NOT NULL, source_digest TEXT NOT NULL, previous_digest TEXT NOT NULL,
 old_time TEXT NOT NULL, old_next REAL NOT NULL, new_time TEXT NOT NULL, new_next REAL NOT NULL,
 timezone TEXT NOT NULL, applied REAL NOT NULL, route_digest TEXT NOT NULL, proof_digest TEXT NOT NULL, digest TEXT NOT NULL,
 PRIMARY KEY(schedule_id, revision), CHECK(revision>0),CHECK(old_next>applied),CHECK(new_next>applied))"""


def _exists(db):
    return bool(
        db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='studio_briefing_time_revisions'"
        ).fetchone()
    )


def has_revision(db, schedule_id):
    return _exists(db) and bool(
        db.execute(
            "SELECT 1 FROM studio_briefing_time_revisions WHERE schedule_id=? LIMIT 1", (schedule_id,)
        ).fetchone()
    )


def _original(db, account, schedule_id):
    row = db.execute(
        "SELECT t.* FROM tasks t WHERE t.id=? AND t.account_id=? AND t.epoch=? AND t.kind='action' AND t.state='verified'",
        (schedule_id, account["id"], account["epoch"]),
    ).fetchone()
    if not row or blocked(db, account["id"], schedule_id) or private_action(db, account["id"], schedule_id):
        return None
    task = dict(row)
    task["args"] = json.loads(task["args"])
    task["result"] = json.loads(task["result"])
    env = task["args"]
    result = task["result"]
    if (
        env.get("name") != "briefing.schedule"
        or env.get("approval_required", True) is not True
        or type(task["approved_until"]) not in (float, int)
        or task["approved_until"] <= task["created"]
        or set(env.get("arguments", {})) != {"local_time"}
        or not _match(_CLOCK, env["arguments"]["local_time"])
        or task["action_digest"] != _action_digest(account["id"], schedule_id, env)
        or not result
        or result.get("schedule_id") != schedule_id
        or result.get("enabled") is not True
    ):
        return None
    audit = db.execute(
        "SELECT detail FROM activity WHERE account_id=? AND task_id=? AND event='verified'",
        (account["id"], schedule_id),
    ).fetchall()
    if len(audit) != 1 or audit[0]["detail"] != encode({"error": None}):
        return None
    return task


def _chain_digest(row):
    return _hash(
        [VERSION]
        + [
            row[k]
            for k in (
                "schedule_id",
                "account_id",
                "revision",
                "source_digest",
                "previous_digest",
                "old_time",
                "old_next",
                "new_time",
                "new_next",
                "timezone",
                "applied",
                "route_digest",
                "proof_digest",
            )
        ]
    )


def chain(db, account, schedule):
    """Original receipt + append-only exact owner revisions; no live provider."""
    try:
        task = _original(db, account, schedule["id"])
        if (
            not task
            or schedule["kind"] != "briefing"
            or schedule["account_id"] != account["id"]
            or json.loads(schedule["args"]) != {}
        ):
            return None
        previous = task["action_digest"]
        clock = task["args"]["arguments"]["local_time"]
        zones = {account["timezone"]}
        count = 0
        reviewed_zone = None
        reviewed_route = None
        stamp = task["created"]
        source_zone = db.execute(
            "SELECT m.intake_timezone FROM owner_action_links l JOIN messages m ON m.event_id=l.event_id AND m.account_id=l.account_id AND m.role='user' WHERE l.account_id=? AND l.action_id=? LIMIT 1",
            (account["id"], schedule["id"]),
        ).fetchone()
        if source_zone and source_zone[0]:
            ZoneInfo(source_zone[0])
            zones.add(source_zone[0])
        rows = (
            db.execute(
                "SELECT * FROM studio_briefing_time_revisions WHERE schedule_id=? ORDER BY revision LIMIT 101",
                (schedule["id"],),
            ).fetchall()
            if _exists(db)
            else []
        )
        if len(rows) > 100:
            return None
        for r in rows:
            count += 1
            if (
                r["revision"] != count
                or r["account_id"] != account["id"]
                or r["source_digest"] != task["action_digest"]
                or r["previous_digest"] != previous
                or r["old_time"] != clock
                or not _match(_CLOCK, r["new_time"])
                or r["new_time"] == clock
                or r["applied"] < stamp
                or not all(
                    type(r[k]) in (int, float) and math.isfinite(r[k])
                    for k in ("old_next", "new_next", "applied")
                )
                or not r["old_next"] > r["applied"]
                or not r["new_next"] > r["applied"]
                or not _match(_DIGEST, r["route_digest"])
                or (reviewed_route is not None and r["route_digest"] != reviewed_route)
                or not _match(_DIGEST, r["proof_digest"])
                or r["digest"] != _chain_digest(r)
            ):
                return None
            ZoneInfo(r["timezone"])
            zones.add(r["timezone"])
            reviewed_zone = r["timezone"]
            reviewed_route = r["route_digest"]
            audit = db.execute(
                "SELECT 1 FROM activity WHERE account_id=? AND task_id=? AND event='studio-briefing-time-confirmed' AND detail=? LIMIT 2",
                (
                    account["id"],
                    schedule["id"],
                    encode({"revision": count, "digest": r["digest"], "proof_digest": r["proof_digest"]}),
                ),
            ).fetchall()
            if len(audit) != 1:
                return None
            previous = r["digest"]
            clock = r["new_time"]
            stamp = r["applied"]
        if schedule["local_time"] != clock:
            return None
        return {
            "revision": count,
            "digest": previous,
            "task": task,
            "zones": sorted(zones),
            "reviewed_zone": reviewed_zone,
            "reviewed_route": reviewed_route,
        }
    except _ERRORS:
        return None


def effective_current(db, account, schedule):
    return chain(db, account, schedule) is not None


def _same_day(db, account, schedule_id, at, zones, *, generated_at=None):
    # Any already generated occurrence (even cancelled/uncertain) suppresses
    # another same-local-day occurrence, including across prior zone revisions.
    rows = db.execute(
        "SELECT created FROM tasks WHERE account_id=? AND parent=? AND kind='briefing' AND created>=? AND created<=?",
        (account, schedule_id, at - 172800, at + 172800),
    ).fetchall()
    stamps = [r[0] for r in rows] + ([generated_at] if generated_at is not None else [])
    for zone_name in zones:
        zone = ZoneInfo(zone_name)
        day = datetime.fromtimestamp(at, zone).date()
        if any(datetime.fromtimestamp(stamp, zone).date() == day for stamp in stamps):
            return True
    return False


def next_without_duplicate(db, account, schedule_id, clock, zone, after, zones, *, generated_at=None):
    candidate = next_occurrence(clock, zone, after)
    for _ in range(4):
        if not _same_day(db, account, schedule_id, candidate, zones, generated_at=generated_at):
            return candidate
        candidate = next_occurrence(clock, zone, candidate)
    raise ProviderError("briefing-revision-duplicate-window")


def _route_digest(db, account_id, binding):
    route = db.execute(
        "SELECT owner,number,provider_account,sms_provider FROM accounts WHERE id=? AND enabled=1 AND provisioned=1 AND sms_provider!='local'",
        (account_id,),
    ).fetchone()
    return _hash([*route, binding]) if route else None


def occurrence_route_current(db, account_id, occurrence_id):
    """Keep pre-revision children intact; fence revised future work at dispatch."""
    if not occurrence_id or not _exists(db):
        return True
    occurrence = db.execute(
        "SELECT parent,created FROM tasks WHERE id=? AND account_id=? AND kind='briefing'",
        (occurrence_id, account_id),
    ).fetchone()
    if not occurrence or not has_revision(db, occurrence["parent"]):
        return True
    try:
        first = db.execute(
            "SELECT applied FROM studio_briefing_time_revisions WHERE schedule_id=? ORDER BY revision LIMIT 1",
            (occurrence["parent"],),
        ).fetchone()
        if first and occurrence["created"] <= first["applied"]:
            return True
        schedule = db.execute(
            "SELECT * FROM schedules WHERE id=? AND account_id=?", (occurrence["parent"], account_id)
        ).fetchone()
        account = db.execute(
            "SELECT id,epoch,timezone FROM accounts WHERE id=? AND enabled=1 AND provisioned=1", (account_id,)
        ).fetchone()
        checked = chain(db, dict(account), schedule) if account and schedule else None
        if not checked:
            return False
        task = checked["task"]
        binding = task["approval_binding"] or task["args"].get("messages_binding")
        return _route_digest(db, account_id, binding) == checked["reviewed_route"]
    except _ERRORS:
        return False


def tick_revision(pilot, db, row, now):
    """Revised schedule only: fail closed or advance without duplicate/quiet contact."""
    if not has_revision(db, row["id"]):
        return ("legacy", None)
    try:
        account = db.execute(
            "SELECT id,epoch,timezone,preferences FROM accounts WHERE id=? AND enabled=1 AND provisioned=1",
            (row["account_id"],),
        ).fetchone()
        if not account:
            return ("unavailable", None)
        checked = chain(db, dict(account), row)
        if not checked or checked["reviewed_zone"] != account["timezone"]:
            return ("unavailable", None)
        task = checked["task"]
        binding = task["approval_binding"] or task["args"].get("messages_binding")
        if (
            not pilot.messages_binding_current(row["account_id"], binding)
            or _route_digest(db, row["account_id"], binding) != checked["reviewed_route"]
        ):
            return ("unavailable", None)
        duplicate = _same_day(db, row["account_id"], row["id"], now, checked["zones"])
        allowed = contact_decision(json.loads(account["preferences"]), now, channel="sms")["allowed"] is True
        ready = not duplicate and allowed
        next_at = next_without_duplicate(
            db,
            row["account_id"],
            row["id"],
            row["local_time"],
            account["timezone"],
            now,
            checked["zones"],
            generated_at=now if ready else None,
        )
        return ("ready" if ready else "skip", next_at)
    except _ERRORS:
        return ("unavailable", None)


def _snapshot(session, db, scope, generation, id, new_time):
    account = _account(session, scope, generation, db)
    if (
        not account
        or not session.local_review_enabled
        or not _match(_CLOCK, new_time)
        or not db.execute(
            "SELECT 1 FROM studio_session_origins WHERE session_id=? AND mode='normal'", (session.id,)
        ).fetchone()
    ):
        return None
    schedule = _target(_page(session, scope, generation, db), id)
    row = db.execute(
        "SELECT * FROM schedules WHERE id=? AND account_id=? AND kind='briefing' AND enabled=1",
        (id, session.account_id),
    ).fetchone()
    now = session.store.clock()
    if not schedule or not row or row["next_at"] <= now or row["local_time"] == new_time:
        return None
    checked = chain(db, account, row)
    if not checked or checked["revision"] >= 100:
        return None
    task = checked["task"]
    binding = task["approval_binding"] or task["args"].get("messages_binding")
    if not session.pilot.messages_binding_current(session.account_id, binding):
        return None
    prefs = db.execute(
        "SELECT preferences,owner,number,provider_account,sms_provider FROM accounts WHERE id=? AND epoch=?",
        (session.account_id, account["epoch"]),
    ).fetchone()
    if not prefs:
        return None
    route_digest = _route_digest(db, session.account_id, binding)
    if not route_digest or (checked["reviewed_route"] and route_digest != checked["reviewed_route"]):
        return None
    policy = json.loads(prefs["preferences"])
    zone = account["timezone"]
    next_at = next_without_duplicate(db, session.account_id, id, new_time, zone, now, checked["zones"])
    decision = contact_decision(policy, next_at, channel="sms")
    if decision.get("allowed") is not True:
        return None
    return {
        "schedule_id": id,
        "source_digest": task["action_digest"],
        "revision": checked["revision"],
        "chain_digest": checked["digest"],
        "old_time": row["local_time"],
        "old_next": row["next_at"],
        "new_time": new_time,
        "new_next": next_at,
        "timezone": zone,
        "route_digest": route_digest,
        "policy_digest": _hash(policy),
    }


def _proof_digest(session, scope, generation, snapshot, expires):
    return _hash(
        [VERSION, session.id, session.account_id, session.epoch, scope, generation, snapshot, expires]
    )


def prepare(session, scope, generation, id, new_time):
    try:
        if not _match(_ID, id) or not _match(_CLOCK, new_time):
            return None
        with session.lock, session.store.read_db(timeout=0.05) as db:
            snapshot = _snapshot(session, db, scope, generation, id, new_time)
            if not snapshot:
                return None
            expires = min(session.store.clock() + PROOF_LIFETIME, snapshot["old_next"], snapshot["new_next"])
            return {
                "version": VERSION,
                "scope": scope,
                "generation": generation,
                "snapshot": snapshot,
                "expires_at": expires,
                "digest": _proof_digest(session, scope, generation, snapshot, expires),
            }
    except _ERRORS:
        return None


def confirm(session, scope, generation, id, digest, proof):
    try:
        if (
            type(proof) is not dict
            or proof.get("version") != VERSION
            or proof.get("scope") != scope
            or proof.get("generation") != generation
            or proof.get("digest") != digest
            or not _match(_DIGEST, digest)
            or not _match(_ID, id)
        ):
            return "unavailable"
        with session.lock, session.store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            now = session.store.clock()
            s = proof["snapshot"]
            if (
                s["schedule_id"] != id
                or now >= proof["expires_at"]
                or digest != _proof_digest(session, scope, generation, s, proof["expires_at"])
            ):
                return "changed"
            if _snapshot(session, db, scope, generation, id, s["new_time"]) != s:
                return "changed"
            now = float(session.store.clock())
            if now >= proof["expires_at"] or now >= s["old_next"] or now >= s["new_next"]:
                return "changed"
            # Scope/route/current contact policy and scheduler tick are fenced
            # in this same serialized transaction, not inferred from preview.
            db.execute(_SCHEMA)
            record = {
                "schedule_id": id,
                "account_id": session.account_id,
                "revision": s["revision"] + 1,
                "source_digest": s["source_digest"],
                "previous_digest": s["chain_digest"],
                "old_time": s["old_time"],
                "old_next": s["old_next"],
                "new_time": s["new_time"],
                "new_next": s["new_next"],
                "timezone": s["timezone"],
                "applied": now,
                "route_digest": s["route_digest"],
                "proof_digest": digest,
            }
            record["digest"] = _chain_digest(record)
            db.execute(
                "INSERT INTO studio_briefing_time_revisions VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                tuple(record.values()),
            )
            changed = db.execute(
                "UPDATE schedules SET local_time=?,next_at=? WHERE id=? AND account_id=? AND kind='briefing' AND enabled=1 AND local_time=? AND next_at=?",
                (s["new_time"], s["new_next"], id, session.account_id, s["old_time"], s["old_next"]),
            ).rowcount
            if changed != 1:
                raise ProviderError("briefing-time-source-changed")
            db.execute(
                "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,'studio-briefing-time-confirmed',?,?)",
                (
                    session.account_id,
                    id,
                    encode(
                        {"revision": record["revision"], "digest": record["digest"], "proof_digest": digest}
                    ),
                    now,
                ),
            )
            row = db.execute("SELECT * FROM schedules WHERE id=?", (id,)).fetchone()
            account = _account(session, scope, generation, db)
            if not account or not chain(db, account, row):
                raise ProviderError("briefing-time-unverified")
        with session.store.read_db(timeout=0.05) as db:
            account = _account(session, scope, generation, db)
            row = db.execute(
                "SELECT * FROM schedules WHERE id=? AND account_id=?", (id, session.account_id)
            ).fetchone()
            checked = chain(db, account, row) if account and row else None
            if not checked or checked["digest"] != record["digest"] or row["local_time"] != s["new_time"]:
                return "uncertain"
        return "rescheduled"
    except _ERRORS:
        return "uncertain"
