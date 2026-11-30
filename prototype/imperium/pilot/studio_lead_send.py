"""Exact owner-reviewed lead follow-up Gmail proposal; no automatic send."""

from __future__ import annotations
import json
import secrets
import time
from .contracts import ProviderError
from .google import GMAIL_READ, GMAIL_SEND
from .privacy import blocked
from .store import encode
from .studio_calendar_offer import _ERRORS, _ID, _DIGEST, _hash, _match, _source_row
from .studio_mail_drafts import _payload, _route, grant_ready
from .studio_lead_followup import eligible_recipient
from .leads import owner_lead_tombstoned, _config

PREFIX = "Prepare exact lead follow-up review "
VERSION = "studio-lead-send-v1"
OP = "gmail.send"


def recognizes(text):
    return type(text) is str and (text == PREFIX.rstrip() or text.startswith(PREFIX))


def command(token):
    if not _match(_ID, token):
        raise ValueError()
    return PREFIX + token


def grant_binding(pilot, owner):
    try:
        if not grant_ready(pilot, owner):
            return None
        state = pilot.local_token_store.status(owner, timeout=0.05)
        # Deliberately fail closed on credential replacement/refresh. This
        # narrowly reviewed action may not move to a different Google grant.
        if (
            not all(type(state.get(k)) is str and state[k] for k in ("subject", "email"))
            or type(state.get("revision")) is not int
        ):
            return None
        if not {GMAIL_READ, GMAIL_SEND} <= set(state["scopes"]):
            return None
        return _hash([state["subject"], state["email"], state["revision"], sorted(state["scopes"])])
    except _ERRORS:
        return None


def issue(slot, session, scope, generation, digest):
    """Consume current exact draft review and produce a one-use in-memory intent."""
    with session.lock:
        payload = slot._payload
        slot.retire()
        if not slot._matches(session, scope, generation, digest, payload, "review"):
            return None
        try:
            with session.store.read_db(timeout=0.05) as db:
                from .studio_mail_drafts import _scope

                if not _scope(session, db, scope, generation) or not slot._current(db, payload):
                    return None
                grant = grant_binding(session.pilot, session.account_id)
                route = _route(db, session.account_id)
                if not grant or not route:
                    return None
                args = _payload({k: payload[k] for k in ("to", "subject", "body")})
                row = db.execute(
                    "SELECT * FROM lead_records WHERE id=? AND account_id=?",
                    (payload["lead_id"], session.account_id),
                ).fetchone()
                if row is None:
                    return None
                token = secrets.token_hex(16)
                metadata = {
                    "version": VERSION,
                    "token": token,
                    "workflow_id": payload["workflow_id"],
                    "lead_id": payload["lead_id"],
                    "config_revision": payload["revision"],
                    "config_digest": payload["config_digest"],
                    "record_digest": payload["record_digest"],
                    "original_updated": row["updated"],
                    "payload_digest": _hash(args),
                    "route_digest": route,
                    "grant_digest": grant,
                    "scope": scope,
                    "generation": generation + 1,
                    "session_id": session.id,
                    "expires_at": session.store.clock() + 600,
                }
                return {"text": command(token), "args": args, "metadata": metadata, "generation": generation}
        except _ERRORS:
            return None


def workflow_meta(meta):
    return {k: meta[k] for k in ("workflow_id", "lead_id", "config_revision")} | {"request_id": meta["token"]}


def _saved_source(db, owner, meta, now, args, *, action=None, pending_action=None):
    lead = db.execute(
        "SELECT * FROM lead_records WHERE id=? AND account_id=? AND workflow_id=? AND source='owner'",
        (meta["lead_id"], owner, meta["workflow_id"]),
    ).fetchone()
    config_row = db.execute(
        "SELECT revision,config FROM lead_workflows WHERE id=? AND account_id=?", (meta["workflow_id"], owner)
    ).fetchone()
    if (
        not lead
        or not config_row
        or config_row["revision"] != meta["config_revision"]
        or blocked(db, owner, lead["id"])
        or blocked(db, owner, lead["source_event"])
        or owner_lead_tombstoned(db, owner, lead["id"])
    ):
        return False
    intake_audits = db.execute(
        "SELECT 1 FROM activity WHERE account_id=? AND event='lead-intake' AND detail=? AND created=? LIMIT 2",
        (
            owner,
            encode({"lead_id": lead["id"], "source": "owner", "event_id": lead["source_event"]}),
            lead["created"],
        ),
    ).fetchall()
    if len(intake_audits) != 1:
        return False
    # A partial/broken historical link or audit is not a never-linked lead.
    expected_action = action or pending_action
    linked_tasks = db.execute(
        "SELECT id,args FROM tasks WHERE account_id=? AND kind='action' AND json_extract(args,'$.lead_workflow.lead_id')=? LIMIT 2",
        (owner, lead["id"]),
    ).fetchall()
    if expected_action is None:
        if linked_tasks:
            return False
    else:
        if len(linked_tasks) != 1 or linked_tasks[0]["id"] != expected_action:
            return False
        env = json.loads(linked_tasks[0]["args"])
        if (
            env.get("lead_send_source") != meta
            or env.get("lead_workflow") != workflow_meta(meta)
            or env.get("name") != OP
            or env.get("arguments") != args
            or env.get("approval_required") is not True
        ):
            return False
    action_audits = db.execute(
        "SELECT task_id,detail,created FROM activity WHERE account_id=? AND event='lead-action-proposed' AND json_extract(detail,'$.lead_id')=? LIMIT 2",
        (owner, lead["id"]),
    ).fetchall()
    if action is None:
        if action_audits:
            return False
    elif (
        len(action_audits) != 1
        or action_audits[0]["task_id"] != action
        or action_audits[0]["detail"] != encode(workflow_meta(meta))
    ):
        return False
    config = _config(json.loads(config_row["config"]))
    if _hash(config) != meta["config_digest"]:
        return False
    initial = dict(lead)
    links = db.execute(
        "SELECT * FROM lead_actions WHERE lead_id=? AND account_id=? LIMIT 2", (lead["id"], owner)
    ).fetchall()
    if action is None:
        if links or lead["stage"] != "qualified":
            return False
    else:
        if (
            len(links) != 1
            or links[0]["task_id"] != action
            or lead["stage"] != "followup_proposed"
            or lead["updated"] != links[0]["created"]
        ):
            return False
        link = links[0]
        if (
            link["workflow_id"] != meta["workflow_id"]
            or link["request_id"] != meta["token"]
            or link["revision"] != meta["config_revision"]
            or link["kind"] != "followup"
            or link["action"] != encode({"name": OP, "arguments": args})
            or action_audits[0]["created"] != link["created"]
        ):
            return False
        initial.update(stage="qualified", updated=meta["original_updated"])
    if _hash(initial) != meta["record_digest"] or eligible_recipient(initial, config, now) != args["to"]:
        return False
    return True


def source_current(
    db, owner, event, name, args, meta, now, *, action=None, pending_action=None, require_fresh=True
):
    try:
        if (
            name != OP
            or type(meta) is not dict
            or set(meta)
            != {
                "version",
                "token",
                "workflow_id",
                "lead_id",
                "config_revision",
                "config_digest",
                "record_digest",
                "original_updated",
                "payload_digest",
                "route_digest",
                "grant_digest",
                "scope",
                "generation",
                "session_id",
                "expires_at",
            }
            or meta["version"] != VERSION
            or (require_fresh and now >= meta["expires_at"])
            or _payload(args) != args
            or _hash(args) != meta["payload_digest"]
            or _route(db, owner) != meta["route_digest"]
        ):
            return False
        if not all(
            _match(_DIGEST, meta[k])
            for k in ("config_digest", "record_digest", "payload_digest", "route_digest", "grant_digest")
        ) or not _match(_ID, meta["lead_id"]):
            return False
        turn = _source_row(db, owner, event)
        if (
            not turn
            or turn["session_id"] != meta["session_id"]
            or turn["generation"] != meta["generation"]
            or turn["content"] != command(meta["token"])
            or turn["created"] > now
        ):
            return False
        # Current owner mode/epoch still required, even after the review turn
        # is no longer the current generation during dispatch.
        scope = db.execute(
            "SELECT generation,enabled,muted FROM company_state WHERE account_id=?", (owner,)
        ).fetchone()
        if (scope and (scope["enabled"] or scope["muted"] or scope["generation"] != meta["scope"])) or (
            not scope and meta["scope"] != 0
        ):
            return False
        return _saved_source(db, owner, meta, now, args, action=action, pending_action=pending_action)
    except _ERRORS:
        return False


def link_review(db, owner, event, action, meta, now):
    row = db.execute(
        "SELECT args,due FROM tasks WHERE id=? AND account_id=? AND state='proposed'", (action, owner)
    ).fetchone()
    if not row:
        raise ProviderError("lead-review-unavailable")
    env = json.loads(row["args"])
    if not source_current(db, owner, event, env["name"], env["arguments"], meta, now, pending_action=action):
        raise ProviderError("lead-review-unavailable")
    db.execute(
        "INSERT INTO lead_actions VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (
            action,
            owner,
            meta["workflow_id"],
            meta["lead_id"],
            meta["token"],
            meta["config_revision"],
            "followup",
            encode({"name": OP, "arguments": env["arguments"]}),
            row["due"],
            None,
            now,
        ),
    )
    if (
        db.execute(
            "UPDATE lead_records SET stage='followup_proposed',updated=? WHERE id=? AND account_id=? AND stage='qualified' AND updated=?",
            (now, meta["lead_id"], owner, meta["original_updated"]),
        ).rowcount
        != 1
    ):
        raise ProviderError("lead-review-unavailable")
    db.execute(
        "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,'lead-action-proposed',?,?)",
        (owner, action, encode(workflow_meta(meta)), now),
    )
    if not source_current(db, owner, event, OP, env["arguments"], meta, now, action=action):
        raise ProviderError("lead-review-unavailable")


def binding_current(pilot, owner, env):
    try:
        meta = env["lead_send_source"]
        return grant_binding(pilot, owner) == meta["grant_digest"]
    except _ERRORS:
        return False


def respond_exact(session, account, text, event, current, *, timings=None):
    """Only the just-consumed authenticated literal UI slot can propose."""
    from .voice_conversation import _propose_review
    from .studio_tasks_create import _normal_scope

    reply = ("The exact lead follow-up review is unavailable or changed. Nothing was sent.", None)
    with session.lock:
        intent = getattr(session, "_lead_send_intent", None)
        session._lead_send_intent = None
    if not intent or intent["text"] != text or intent["generation"] + 1 != session.generation:
        return reply
    args, meta = intent["args"], intent["metadata"]
    store, owner = session.store, session.account_id

    def fresh():
        if not current() or not binding_current(session.pilot, owner, {"lead_send_source": meta}):
            return False
        with store.read_db() as db:
            return _normal_scope(session, db, meta["scope"]) and source_current(
                db, owner, event, OP, args, meta, store.clock()
            )

    if not fresh():
        return reply
    begun = time.monotonic()
    action, route = _propose_review(
        session.pilot, account, event, OP, args, current=fresh, local_review=True, lead_send_source=meta
    )
    if timings is not None:
        timings.update(
            model_ms=0.0,
            proposal_ms=(time.monotonic() - begun) * 1000,
            planning_path="exact-lead-followup-review",
            tool_state="not-dispatched",
        )
    if not action or route != "LOCAL":
        return reply
    return (
        "Review the exact lead recipient, subject and message before sending. Nothing has been sent.",
        action,
    )
