"""Exact saved sent-mailbox receipt -> owner-confirmed local lead stage."""

from __future__ import annotations

import json
import re
import secrets
from .contracts import ProviderError
from .leads import _instant
from .privacy import blocked
from .presence import private_action
from .store import _action_digest, encode, utc
from .studio_calendar_offer import _ERRORS, _DIGEST, _hash, _match
from .studio_lead_intake import _binding, PROOF_LIFETIME
from .studio_lead_queue import MAX_WORKFLOWS, MAX_LEADS, _workflow, _lead
from .studio_lead_send import source_current, binding_current
from .studio_mail_drafts import _payload, _route

VERSION = "studio-lead-verified-stage-v1"
_EVENT = "studio-lead-followup-recorded"
_WORKFLOW = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")
_MASK = re.compile(r"…[a-f0-9]{6}\Z")


def _normal(session, db, scope, generation):
    return (
        _binding(session, scope, generation, db)
        and db.execute(
            "SELECT 1 FROM studio_session_origins WHERE session_id=? AND mode='normal'",
            (session.id,),
        ).fetchone()
        is not None
    )


def _select(db, session, workflow_id, lead_label, updated_at, task_label):
    now = session.store.clock()
    owner = session.account_id
    workflows = {
        row["id"]: item
        for row in db.execute(
            "SELECT id,revision,config FROM lead_workflows WHERE account_id=? ORDER BY id LIMIT ?",
            (owner, MAX_WORKFLOWS),
        )
        if (item := _workflow(row, now))
    }
    if workflow_id not in workflows:
        return None
    rows = db.execute(
        "SELECT * FROM lead_records r WHERE account_id=? AND source='owner' AND workflow_id IN (SELECT value FROM json_each(?)) "
        "AND NOT EXISTS(SELECT 1 FROM privacy_items p WHERE p.account_id=r.account_id AND p.item_id IN (r.id,r.source_event)) "
        "ORDER BY updated DESC,id DESC LIMIT ?",
        (owner, encode(list(workflows)), MAX_LEADS),
    ).fetchall()
    matches = [
        row
        for row in rows
        if row["workflow_id"] == workflow_id
        and "…" + row["id"][-6:] == lead_label
        and utc(row["updated"]) == updated_at
    ]
    if len(matches) != 1:
        return None
    lead = matches[0]
    view = _lead(db, session, lead, workflows, now, True)
    link = view and view["linked_action"]
    if (
        not link
        or view["saved_stage"] != "followup_proposed"
        or view["saved_qualification"] != "qualified"
        or link.get("task_label") != task_label
        or link.get("kind") != "followup"
        or link.get("state") != "verified"
        or link.get("phase") != "issuing"
        or link.get("current_workflow_revision") is not True
    ):
        return None
    links = db.execute(
        "SELECT * FROM lead_actions WHERE account_id=? AND workflow_id=? AND lead_id=? LIMIT 2",
        (owner, workflow_id, lead["id"]),
    ).fetchall()
    if len(links) != 1 or "…" + links[0]["task_id"][-6:] != task_label:
        return None
    return dict(lead), dict(links[0])


def _audits(db, owner, task, env, receipt, now):
    marker = env["local_review"]
    events = {
        "channel-proposal": encode({"source": "local-browser", "event_id": marker["event_id"]}),
        "local-review-approved": encode({"digest": task["action_digest"], "source": marker}),
        "verified": encode({"error": None}),
    }
    times = {}
    for event, expected in events.items():
        rows = db.execute(
            "SELECT detail,created FROM activity WHERE account_id=? AND task_id=? AND event=? LIMIT 2",
            (owner, task["id"], event),
        ).fetchall()
        if len(rows) != 1 or rows[0]["detail"] != expected:
            return False
        times[event] = rows[0]["created"]
    return (
        task["created"]
        <= times["channel-proposal"]
        <= times["local-review-approved"]
        <= _instant(receipt["retrieved_at"])
        <= times["verified"]
        <= now
        and _instant(receipt["retrieved_at"]) < task["approved_until"]
        and task["approved_until"] <= task["expires"]
    )


def _snapshot(session, db, scope, generation, selection):
    if not _normal(session, db, scope, generation):
        return None
    selected = _select(db, session, *selection)
    if not selected:
        return None
    lead, link = selected
    owner = session.account_id
    now = session.store.clock()
    task_row = db.execute(
        "SELECT * FROM tasks WHERE id=? AND account_id=? AND kind='action' AND epoch=? AND state='verified' AND stage='issuing'",
        (link["task_id"], owner, session.epoch),
    ).fetchone()
    if not task_row or blocked(db, owner, link["task_id"]) or private_action(db, owner, link["task_id"]):
        return None
    task = dict(task_row)
    env = json.loads(task["args"])
    receipt = json.loads(task["result"])
    args = _payload(env["arguments"])
    marker = env["local_review"]
    meta = env["lead_send_source"]
    if (
        env["name"] != "gmail.send"
        or env["approval_required"] is not True
        or "messages_binding" in env
        or task["approval_binding"] is not None
        or type(task["approved_until"]) not in (int, float)
        or task["action_digest"] != _action_digest(owner, task["id"], env)
        or not source_current(
            db,
            owner,
            marker["event_id"],
            "gmail.send",
            args,
            meta,
            now,
            action=task["id"],
            require_fresh=False,
        )
        or not binding_current(session.pilot, owner, env)
    ):
        return None
    data = receipt["data"]
    if (
        set(receipt) != {"provider", "operation", "external_id", "retrieved_at", "data", "verified"}
        or receipt["provider"] != "google"
        or receipt["operation"] != "gmail.send"
        or receipt["verified"] is not True
        or not all(
            type(v) is str and v
            for v in (
                receipt["external_id"],
                data["thread_id"],
                data["message_id"],
                data["submitted_message_id"],
            )
        )
        or data["status"] != "verified-in-sent-mailbox"
        or data["recipient_delivery"] != "unknown"
        or data["to"] != args["to"]
        or data["subject"] != args["subject"]
        or data["message_id"] != data["submitted_message_id"]
        or not _audits(db, owner, task, env, receipt, now)
    ):
        return None
    tokens = session.pilot.local_token_store
    if tokens is None or tokens.read_verified_write(owner, task["id"], "gmail.send", args) != receipt:
        return None
    if db.execute(
        "SELECT 1 FROM activity WHERE account_id=? AND task_id=? AND event=?", (owner, task["id"], _EVENT)
    ).fetchone():
        return None
    if not binding_current(session.pilot, owner, env):
        return None
    return {
        "lead_id": lead["id"],
        "task_id": task["id"],
        "lead_digest": _hash(lead),
        "task_digest": _hash(task),
        "link_digest": _hash(link),
        "receipt_digest": _hash(receipt),
        "grant_digest": meta["grant_digest"],
        "route_digest": meta["route_digest"],
        "recipient": args["to"],
        "subject": args["subject"],
        "verified_at": receipt["retrieved_at"],
        "old_updated": lead["updated"],
        "lead_label": selection[1],
        "task_label": selection[3],
        "workflow_id": selection[0],
        "owner_epoch": session.epoch,
    }


class Selection:
    def __init__(self, session, scope, generation, selection, snapshot):
        self._session = session
        self._scope = scope
        self._generation = generation
        self._selection = selection
        self._snapshot = snapshot
        self._expiry = session.store.clock() + PROOF_LIFETIME
        self._nonce = secrets.token_hex(16)
        self._digest = _hash(
            [
                VERSION,
                session.id,
                session.account_id,
                session.epoch,
                scope,
                generation,
                selection,
                snapshot,
                self._expiry,
                self._nonce,
            ]
        )

    def retire(self):
        with self._session.lock:
            self._snapshot = None

    def _current(self, db):
        return (
            self._snapshot is not None
            and self._session.store.clock() < self._expiry
            and _snapshot(self._session, db, self._scope, self._generation, self._selection) == self._snapshot
        )

    def view(self):
        try:
            session = self._session
            with session.lock, session.store.read_db(timeout=0.05) as db:
                if not self._current(db):
                    self.retire()
                    return None
                s = self._snapshot
                return {
                    "version": VERSION,
                    "scope": self._scope,
                    "generation": self._generation,
                    "digest": self._digest,
                    "expires_at": self._expiry,
                    "workflow_id": s["workflow_id"],
                    "lead_label": s["lead_label"],
                    "task_label": s["task_label"],
                    "updated_at": self._selection[2],
                    "recipient": s["recipient"],
                    "subject": s["subject"],
                    "verified_at": s["verified_at"],
                    "old_stage": "followup_proposed",
                    "new_stage": "followup_verified",
                    "receipt": "verified-in-sent-mailbox",
                    "recipient_delivery": "unknown",
                }
        except _ERRORS:
            self.retire()
            return None

    def confirm(self, session, scope, generation, digest):
        with session.lock:
            snapshot = self._snapshot
            try:
                if (
                    session is not self._session
                    or scope != self._scope
                    or generation != self._generation
                    or digest != self._digest
                    or not _match(_DIGEST, digest)
                ):
                    return "changed"
                with session.store.db(timeout=0.05) as db:
                    db.execute("BEGIN IMMEDIATE")
                    if not self._current(db):
                        return "changed"
                    now = session.store.clock()
                    if now >= self._expiry:
                        return "changed"
                    owner = session.account_id
                    old = db.execute(
                        "SELECT * FROM lead_records WHERE account_id=? AND id=?", (owner, snapshot["lead_id"])
                    ).fetchone()
                    expected = dict(old)
                    expected.update(stage="followup_verified", updated=now)
                    detail = encode(
                        {
                            "lead_id": snapshot["lead_id"],
                            "proof_digest": digest,
                            "prior_lead_digest": snapshot["lead_digest"],
                            "receipt_digest": snapshot["receipt_digest"],
                            "task_digest": snapshot["task_digest"],
                        }
                    )
                    if (
                        db.execute(
                            "UPDATE lead_records SET stage='followup_verified',updated=? WHERE id=? AND account_id=? AND stage='followup_proposed' AND updated=? AND digest=?",
                            (now, snapshot["lead_id"], owner, snapshot["old_updated"], old["digest"]),
                        ).rowcount
                        != 1
                    ):
                        raise ProviderError("lead-outcome-changed")
                    db.execute(
                        "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,?,?,?)",
                        (owner, snapshot["task_id"], _EVENT, detail, now),
                    )
                    if not _committed(session, db, owner, snapshot, expected, detail):
                        raise ProviderError("lead-outcome-unverified")
                with session.store.read_db(timeout=0.05) as db:
                    if not _normal(session, db, scope, generation) or not _committed(
                        session, db, owner, snapshot, expected, detail
                    ):
                        return "uncertain"
                return "recorded"
            except _ERRORS:
                return "uncertain"
            finally:
                self.retire()


def _committed(session, db, owner, snapshot, expected, detail):
    lead = db.execute(
        "SELECT * FROM lead_records WHERE account_id=? AND id=?", (owner, snapshot["lead_id"])
    ).fetchone()
    task = db.execute(
        "SELECT * FROM tasks WHERE account_id=? AND id=?", (owner, snapshot["task_id"])
    ).fetchone()
    link = db.execute(
        "SELECT * FROM lead_actions WHERE account_id=? AND task_id=?", (owner, snapshot["task_id"])
    ).fetchone()
    audits = db.execute(
        "SELECT detail FROM activity WHERE account_id=? AND task_id=? AND event=? LIMIT 2",
        (owner, snapshot["task_id"], _EVENT),
    ).fetchall()
    if (
        not (lead and task and link)
        or blocked(db, owner, lead["id"])
        or blocked(db, owner, lead["source_event"])
        or blocked(db, owner, task["id"])
    ):
        return False
    env = json.loads(task["args"])
    receipt = json.loads(task["result"])
    tokens = session.pilot.local_token_store
    if (
        _route(db, owner) != snapshot["route_digest"]
        or not binding_current(session.pilot, owner, env)
        or tokens is None
        or tokens.read_verified_write(owner, task["id"], "gmail.send", env["arguments"]) != receipt
        or _hash(receipt) != snapshot["receipt_digest"]
    ):
        return False
    return bool(
        lead
        and dict(lead) == expected
        and task
        and _hash(dict(task)) == snapshot["task_digest"]
        and link
        and _hash(dict(link)) == snapshot["link_digest"]
        and len(audits) == 1
        and audits[0]["detail"] == detail
    )


def prepare(session, scope, generation, workflow_id, lead_label, updated_at, task_label):
    selection = (workflow_id, lead_label, updated_at, task_label)
    if (
        not _match(_WORKFLOW, workflow_id)
        or not _match(_MASK, lead_label)
        or not _match(_MASK, task_label)
        or type(updated_at) is not str
        or len(updated_at) > 40
    ):
        return None
    try:
        with session.lock, session.store.read_db(timeout=0.05) as db:
            snapshot = _snapshot(session, db, scope, generation, selection)
            if snapshot is None:
                return None
            return Selection(session, scope, generation, selection, snapshot)
    except _ERRORS:
        return None
