"""Read-only current selected Company home draft reconnect and saved status."""

from datetime import datetime
import json
import re

from .presence import _payload, home_review_context_current
from .profiles import effective_profile
from .receipts import render_receipt
from .revisions import receipt_matches
from .store import identity, utc
from .studio_reference_shelf import _ERRORS, _serial, _time
from .work_status import _home_review_task, _render

VERSION = "studio-home-reconnect-v1"
_HEX = re.compile(r"[0-9a-f]{32}\Z")


def _hex(value):
    return type(value) is str and _HEX.fullmatch(value) is not None


def _current(session, db, scope, generation, priority, now):
    if (
        session.owner_offline
        or not _serial(scope)
        or not _serial(generation)
        or generation != session.generation
        or not _time(now)
        or session._transport_live is None
        or session._carrier_live is not None
        or not session._valid(db)
        or session.busy
        or session.reply is not None
        or session.listening_context is not None
        or session.playback_offer is not None
        or session._repeat_active
        or session._pending_prefix is not None
    ):
        return None
    # Status is read-only: independently running work is not a privacy reason
    # to hide its outcome. Competing private media sessions remain excluded.
    if db.execute(
        "SELECT 1 FROM local_voice_sessions WHERE account_id=? AND id!=? AND expires>? LIMIT 1",
        (session.account_id, session.id, now),
    ).fetchone():
        return None
    if (
        db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='voice_sessions'").fetchone()
        and db.execute(
            "SELECT 1 FROM voice_sessions WHERE account_id=? AND expires>? LIMIT 1", (session.account_id, now)
        ).fetchone()
    ):
        return None
    state = db.execute("SELECT * FROM company_state WHERE account_id=?", (session.account_id,)).fetchone()
    if not state or state["enabled"] != 1 or state["muted"] != 0 or state["generation"] != scope:
        return None
    if session.crew_profile:
        session._check_crew_priority(db, priority)
    else:
        origin = db.execute(
            "SELECT mode FROM studio_session_origins WHERE session_id=?", (session.id,)
        ).fetchone()
        if origin is None or origin[0] != "normal":
            return None
    if db.execute(
        "SELECT 1 FROM privacy_jobs WHERE id=? AND state!='complete'",
        (identity(session.account_id, "company-content-erasure", state["context"]),),
    ).fetchone():
        return None
    return state


def _linked_status(db, account, draft, now, crew):
    no_task = {"task": None, "receipt_at": None}
    if draft["epoch"] != account["epoch"]:
        return {
            **no_task,
            "outcome": "unconfirmed",
            "message": "Account permissions changed after this draft. No current saved outcome is confirmed here.",
        }
    if draft["review_id"] is None:
        if (
            draft["state"] == "queued-local"
            and not db.execute(
                "SELECT 1 FROM tasks WHERE account_id=? AND id=?",
                (account["id"], identity(account["id"], "action", "home:" + draft["id"])),
            ).fetchone()
        ):
            return {
                **no_task,
                "outcome": "local-only",
                "message": "This draft is saved locally; no submission for review or send is recorded.",
            }
        return {
            **no_task,
            "outcome": "unconfirmed",
            "message": "The saved local draft state does not establish a current review or send outcome.",
        }
    if crew:
        return {
            **no_task,
            "outcome": "unconfirmed",
            "message": "This local crew profile has no sending route. Its saved state does not establish a send outcome.",
        }
    task = _home_review_task(db, account, draft)
    if task is None:
        return {
            **no_task,
            "outcome": "unconfirmed",
            "message": "The exact linked task or payload could not be verified from this local journal. Do not assume it was sent.",
        }
    if (
        not _hex(task["id"])
        or task["state"]
        not in {"proposed", "waiting", "running", "verified", "failed", "uncertain", "cancelled"}
        or task["stage"] not in {"ready", "issuing", "submitted", "reconciled", "verified"}
    ):
        return {
            **no_task,
            "outcome": "unconfirmed",
            "message": "The exact linked task state is not a recognized local outcome.",
        }
    meta = {"id": task["id"], "state": task["state"], "stage": task["stage"]}
    base = {"task": meta, "receipt_at": None}
    if task["state"] == "verified":
        receipt = task.get("result")
        if receipt_matches(task, receipt):
            try:
                observed = datetime.fromisoformat(receipt["retrieved_at"].replace("Z", "+00:00"))
                if (
                    observed.tzinfo is None
                    or not _time(observed.timestamp())
                    or observed.timestamp() > now + 1
                ):
                    raise ValueError()
                message = render_receipt(
                    "gmail.send",
                    receipt,
                    task["args"]["arguments"],
                    profile=effective_profile(account["preferences"], "voice"),
                    timezone=account["timezone"],
                    spoken_status=True,
                    allow_fallback=False,
                )
                if message:
                    return {
                        **base,
                        "receipt_at": utc(observed.timestamp()),
                        "outcome": "verified-saved",
                        "message": message
                        + " This is a saved provider receipt; no new provider check was made.",
                    }
            except (KeyError, TypeError, ValueError, OverflowError):
                pass
        return {
            **base,
            "outcome": "unconfirmed",
            "message": "The journal labels this task verified, but the exact saved provider receipt could not be confirmed. Recipient delivery is unconfirmed; do not infer a send.",
        }
    if task["state"] == "proposed" and not home_review_context_current(db, account["id"], task["id"]):
        return {
            **base,
            "outcome": "review-required",
            "message": "The earlier review is no longer active. A fresh exact review is required; no new review or send was requested here.",
        }
    reply, evidence = _render(db, task, account, now, "voice", rechecked=False)
    resolution = evidence.get("resolution")
    if (
        task["state"] == "cancelled"
        and task["stage"] == "ready"
        or resolution in {"not-dispatched", "expired-before-dispatch", "rate-limited"}
    ):
        outcome = "review-required" if draft["state"] == "review-required" else "not-dispatched"
    elif (
        resolution in {"outcome-unconfirmed", "held-for-correction"}
        or task["state"] == "uncertain"
        or task["stage"] == "issuing"
    ):
        outcome = "in-progress" if evidence.get("progress") == "active-lease" else "uncertain"
    elif task["state"] == "proposed":
        outcome = "pending-review"
    elif task["state"] in {"waiting", "running"}:
        outcome = "queued"
    else:
        outcome = "unconfirmed"
    return {**base, "outcome": outcome, "message": reply}


def inspect(session, scope, generation, draft_id, version, priority):
    denied = {"status": "unavailable"}
    if not _hex(draft_id) or not _hex(version):
        return denied
    try:
        with session.lock, session.store.read_db(timeout=0.1) as db:
            now = session.store.clock()
            state = _current(session, db, scope, generation, priority, now)
            if state is None:
                return denied
            account_row = db.execute(
                "SELECT id,epoch,preferences,timezone,sms_provider FROM accounts WHERE id=?",
                (session.account_id,),
            ).fetchone()
            account = dict(account_row)
            account["preferences"] = json.loads(account["preferences"])
            draft = db.execute(
                "SELECT * FROM home_drafts WHERE account_id=? AND context=? AND id=?",
                (session.account_id, state["context"], draft_id),
            ).fetchone()
            if (
                draft is None
                or not _serial(draft["edit_revision"])
                or identity("home-draft-edit", draft_id, draft["edit_revision"]) != version
            ):
                return {"status": "changed"}
            if db.execute(
                "SELECT 1 FROM home_draft_retired WHERE account_id=? AND context=? AND id=?",
                (session.account_id, state["context"], draft_id),
            ).fetchone():
                return denied
            _payload(draft["payload"])
            link = state["link"] if state["link"] in {"online", "offline", "unknown"} else "unknown"
            boundary = state["link_changed_at"]
            # Legacy timestamps and prior-session online markers are not fresh
            # confirmation. No state here is actual network availability.
            observed = utc(boundary) if _time(boundary) and boundary <= now + 1 else None
            marker = (
                "unconfirmed"
                if link == "unknown" or observed is None
                else "this-session"
                if boundary >= session.started_at
                else "prior-session"
            )
            result = _linked_status(db, account, draft, now, session.crew_profile)
            route = (
                "local-profile-no-send"
                if session.crew_profile
                else "configured-not-checked"
                if "gmail.send" in session.pilot.capabilities
                else "not-configured"
            )
            if session.crew_profile:
                session._check_crew_priority(db, priority)
            if not session._valid(db):
                return denied
            return {
                "status": "inspected",
                "version": VERSION,
                "context": state["context"],
                "draft_id": draft_id,
                "draft_version": version,
                "as_of": utc(now),
                "link": link,
                "link_marker": marker,
                "link_observed_at": observed,
                "route": route,
                "draft_epoch_current": draft["epoch"] == account["epoch"],
                **result,
            }
    except _ERRORS:
        return denied
