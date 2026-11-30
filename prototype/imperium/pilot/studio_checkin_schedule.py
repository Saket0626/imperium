"""Read-only check-in plans; exact consent save only for injected route admission."""

from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
import secrets
from zoneinfo import ZoneInfo

from . import company_controls as company
from .policy import contact_decision
from .store import encode, utc
from .studio_offline_handoff import _context
from .studio_reference_shelf import _ERRORS, _time


VERSION = "studio-checkin-plan-v1"
REVIEW_SECONDS = 90
_CLOCK = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]\Z")
_ZONE = re.compile(r"[A-Za-z0-9_+/-]{1,64}\Z")
_TOKEN = re.compile(r"[0-9a-f]{32}\Z")
_REQUEST = re.compile(r"[0-9a-f]{24}\Z")
_PHONE = re.compile(r"\+[1-9][0-9]{7,14}\Z")


@dataclass(frozen=True)
class RouteAdmission:
    """Independent exact route admission; only synthetic fixture injection now.

    No normal local owner launcher or configuration creates this admission.
    """

    account: str
    epoch: int
    owner: str
    number: str
    provider: str
    provider_account: str
    journal: str


@dataclass(frozen=True)
class Pending:
    session: str
    account: str
    scope: int
    generation: int
    context: str
    token: str
    expires: float
    cadence: str
    local_time: str
    timezone: str
    weekday: int | None
    next_at: float
    fingerprint: str


def _proposal(cadence, local_time, timezone, weekday):
    if (
        type(cadence) is not str
        or cadence not in {"daily", "weekly"}
        or type(local_time) is not str
        or _CLOCK.fullmatch(local_time) is None
        or type(timezone) is not str
        or _ZONE.fullmatch(timezone) is None
    ):
        return None
    if (
        cadence == "daily"
        and weekday is not None
        or cadence == "weekly"
        and (type(weekday) is not int or not 0 <= weekday <= 6)
    ):
        return None
    try:
        company.next_slot(local_time, timezone, 1_700_000_000, weekday)
    except (ValueError, KeyError, OverflowError):
        return None
    return {
        "kind": "schedule",
        "cadence": cadence,
        "local_time": local_time,
        "timezone": timezone,
        "weekday": weekday,
    }


def _route(account, store):
    if (
        not account
        or not account["enabled"]
        or not account["provisioned"]
        or account["sms_provider"] not in {"bandwidth", "twilio"}
        or not all(type(account[k]) is str and _PHONE.fullmatch(account[k]) for k in ("owner", "number"))
        or account["owner"] == account["number"]
    ):
        return None
    provider = account["sms_provider"]
    if type(account["provider_account"]) is not str or not re.fullmatch(
        r"AC[0-9a-fA-F]{32}" if provider == "twilio" else r"[1-9][0-9]{0,19}", account["provider_account"]
    ):
        return None
    return RouteAdmission(
        account["id"],
        account["epoch"],
        account["owner"],
        account["number"],
        provider,
        account["provider_account"],
        str(Path(store.path).resolve()),
    )


def _current(session, db, scope, generation, proposal, admission, now):
    if session.owner_offline or session.crew_profile or not _time(now):
        return None
    binding = _context(session, db, scope, generation)
    if binding is None:
        return None
    context = binding[0]
    account = db.execute(
        "SELECT id,owner,number,sms_provider,provider_account,timezone,preferences,enabled,provisioned,epoch FROM accounts WHERE id=?",
        (session.account_id,),
    ).fetchone()
    route = _route(account, session.store)
    if route is None or route.epoch != session.epoch:
        return None
    value = company.settings_db(db, session.account_id, context)
    anchor = company._checkin_route(db, session.account_id, value["anchor"]) if value["anchor"] else None
    state = db.execute(
        "SELECT link,selected_at FROM company_state WHERE account_id=?", (session.account_id,)
    ).fetchone()
    if state is None:
        return None
    link = state["link"]
    prefs = json.loads(account["preferences"])
    slot = company.next_slot(proposal["local_time"], proposal["timezone"], now, proposal["weekday"])
    if not _time(slot) or slot <= now:
        return None
    sample = company.preview(prefs)
    decision = contact_decision(prefs, slot, channel="sms")
    reason = "fixture-admitted"
    if value["cadence"] != "off" and anchor is None:
        reason = "unconfirmed-existing-route"
    elif value["cadence"] != "off" and anchor["binding"] is not None:
        reason = "native-route"
    elif link == "offline":
        reason = "link-offline"
    elif type(admission) is not RouteAdmission or admission != route:
        reason = "no-studio-admission"
    plan = {
        "version": VERSION,
        "context": context,
        "cadence": proposal["cadence"],
        "time": proposal["local_time"],
        "timezone": proposal["timezone"],
        "weekday": proposal["weekday"],
        "slot_at": utc(slot),
        "slot_local": datetime.fromtimestamp(slot, ZoneInfo(proposal["timezone"])).strftime(
            "%Y-%m-%d %H:%M %Z"
        ),
        "owner_suffix": route.owner[-4:],
        "provider": route.provider,
        "analog_link": link if link in {"online", "offline", "unknown"} else "unknown",
        "sample": sample,
        "routine_at_slot": {"allowed": decision["allowed"] is True, "reason": decision["reason"]},
        "eligible": reason == "fixture-admitted",
        "reason": reason,
    }
    fingerprint = sha256(
        encode(
            [
                VERSION,
                route.__dict__,
                context,
                scope,
                generation,
                dict(state),
                {
                    k: value[k]
                    for k in (
                        "cadence",
                        "local_time",
                        "timezone",
                        "weekday",
                        "next_at",
                        "anchor",
                        "consent_epoch",
                        "revision",
                        "source",
                        "updated",
                    )
                },
                None if anchor is None else anchor["binding"],
                company._prior_checkin_edit(db, session.account_id),
                {
                    k: prefs.get(k)
                    for k in (
                        "timezone",
                        "quiet_start",
                        "quiet_end",
                        "preferred_channels",
                        "temporary_restriction",
                    )
                },
                proposal,
                plan,
            ]
        ).encode()
    ).hexdigest()
    return context, slot, plan, fingerprint


def preview(session, scope, generation, cadence, local_time, timezone, weekday, admission=None):
    change = _proposal(cadence, local_time, timezone, weekday)
    if change is None:
        return None, {"status": "unavailable"}
    try:
        with session.lock, session.store.read_db(timeout=0.05) as db:
            now = session.store.clock()
            current = _current(session, db, scope, generation, change, admission, now)
            if current is None:
                return None, {"status": "unavailable"}
            context, slot, plan, fingerprint = current
            pending = None
            if plan["eligible"]:
                pending = Pending(
                    session.id,
                    session.account_id,
                    scope,
                    generation,
                    context,
                    secrets.token_hex(16),
                    min(now + REVIEW_SECONDS, session.expires),
                    cadence,
                    local_time,
                    timezone,
                    weekday,
                    slot,
                    fingerprint,
                )
            return pending, {
                "status": "preview",
                "plan": plan,
                "token": pending.token if pending else None,
                "expires_at": utc(pending.expires) if pending else None,
            }
    except _ERRORS:
        return None, {"status": "unavailable"}


def confirm(session, pending, scope, generation, token, confirmed, request, admission=None):
    denied = {"status": "unavailable"}
    if (
        type(pending) is not Pending
        or type(token) is not str
        or _TOKEN.fullmatch(token) is None
        or confirmed is not True
        or type(request) is not str
        or _REQUEST.fullmatch(request) is None
        or pending.token != token
        or pending.session != session.id
        or pending.account != session.account_id
        or pending.scope != scope
        or pending.generation != generation
    ):
        return denied
    change = _proposal(pending.cadence, pending.local_time, pending.timezone, pending.weekday)
    if change is None:
        return denied
    try:
        with session.lock, session.store.db(timeout=0.05) as db:
            db.execute("BEGIN IMMEDIATE")
            now = session.store.clock()
            if now >= pending.expires:
                return {"status": "expired"}
            current = _current(session, db, scope, generation, change, admission, now)
            if current is None:
                return denied
            context, slot, plan, fingerprint = current
            if (
                context != pending.context
                or slot != pending.next_at
                or fingerprint != pending.fingerprint
                or not plan["eligible"]
            ):
                return {"status": "changed"}
            value = company.configure_db(
                session.store,
                db,
                session.account_id,
                context,
                change,
                source="studio-checkin-schedule:" + request,
            )
            if (
                value["next_at"] != pending.next_at
                or value["cadence"] != pending.cadence
                or value["local_time"] != pending.local_time
                or value["timezone"] != pending.timezone
                or value["weekday"] != pending.weekday
            ):
                raise ValueError("checkin-preview-changed")
            if (
                db.execute(
                    "UPDATE company_state SET generation=generation+1 WHERE account_id=? AND context=? AND generation=? AND enabled=1 AND muted=0",
                    (session.account_id, context, scope),
                ).rowcount
                != 1
            ):
                raise ValueError("checkin-context-changed")
            return {"status": "saved", "new_scope": scope + 1, "plan": plan}
    except _ERRORS:
        return denied
