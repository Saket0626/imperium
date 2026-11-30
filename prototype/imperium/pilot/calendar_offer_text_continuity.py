"""Exact delivered Calendar availability reply continuity on authenticated text.

No provider, model, or write authority. Uses existing journal and signed ingress/
delivery evidence rather than a new store of Calendar/recipient content.
"""

from hashlib import sha256
import json
import re

from . import calendar_offer_conversation as natural, calendar_open_times, studio_calendar_offer as exact
from .bandwidth import bandwidth_sms_parts
from .calendar_plan import digest, review_valid
from .contracts import ProviderError
from .presence import current_db, private_action
from .privacy import blocked
from .profiles import effective_profile, render_event
from .provider_time import fresh_provider_time, parse_provider_time
from .revisions import latest_target
from .store import _action_digest, encode, identity, review_text
from .studio_conversation_focus import event_serial
from .work_status import VERSION as STATUS_VERSION, _visible_task

VERSION = "calendar-offer-text-v1"
QUESTION = "calendar_offer_text_question"
ERROR = (
    "I couldn't match that offer to a complete, delivered recent Calendar answer in this thread. "
    "Ask me to show the open times again. Nothing was sent."
)
_UNBOUND = object()


def _digest(value):
    return sha256(value.encode("utf-8")).hexdigest()


def _route(row, binding):
    columns = {"bandwidth_created_at": "bandwidth", "rcs_sent_at": "RCS", "imessage_sent_at": "iMessage"}
    present = [(column, row[column]) for column in (*columns, "telegram_sent_at") if row[column] is not None]
    if len(present) != 1 or present[0][0] not in columns:
        raise ValueError()
    transport = columns[present[0][0]]
    if transport == "bandwidth":
        if binding is not None or row["sms_provider"] != "bandwidth":
            raise ValueError()
    elif type(binding) is not str or not re.fullmatch(r"(?:[a-f0-9]{32}|[a-f0-9]{64}):[a-f0-9]{64}", binding):
        raise ValueError()
    sent_at = present[0][1]
    if not fresh_provider_time(sent_at, row["created"]):
        raise ValueError()
    return transport, sent_at


def _row(db, owner, event, *, binding=_UNBOUND, intake=False):
    if blocked(db, owner, event):
        raise ValueError()
    row = db.execute(
        "SELECT m.id,m.event_id,m.content,m.created,m.prior_message_id,m.intake_timezone,"
        "r.digest,r.created AS receipt_created,r.bandwidth_created_at,r.rcs_sent_at,r.imessage_sent_at,r.telegram_sent_at,"
        "a.epoch,a.timezone,a.preferences,a.sms_provider FROM messages m JOIN receipts r "
        "ON r.account_id=m.account_id AND r.event_id=m.event_id JOIN accounts a ON a.id=m.account_id "
        "WHERE m.account_id=? AND m.event_id=? AND m.role='user' AND a.enabled=1 AND a.provisioned=1 "
        "AND a.sms_provider!='local' AND NOT EXISTS(SELECT 1 FROM company_turns c WHERE c.account_id=a.id AND c.event_id=m.event_id) "
        "AND NOT EXISTS(SELECT 1 FROM company_state c WHERE c.account_id=a.id AND (c.enabled OR c.muted)) "
        "AND NOT EXISTS(SELECT 1 FROM google_connection_changes g WHERE g.account_id=a.id)",
        (owner, event),
    ).fetchone()
    if (
        row is None
        or row["intake_timezone"] != row["timezone"]
        or row["created"] != row["receipt_created"]
        or _digest(row["content"]) != row["digest"]
    ):
        raise ValueError()
    result = dict(row)
    task_id = identity(owner, "conversation", event)
    task = db.execute(
        "SELECT * FROM tasks WHERE id=? AND account_id=? AND epoch=? AND kind='conversation'",
        (task_id, owner, row["epoch"]),
    ).fetchone()
    if task is not None:
        task = dict(task)
        args = json.loads(task["args"])
        if (
            args.get("event_id") != event
            or args.get("text") != row["content"]
            or task["created"] < row["created"]
            or (binding is not _UNBOUND and args.get("messages_binding") != binding)
        ):
            raise ValueError()
        binding = args.get("messages_binding")
        if not current_db(db, owner, task_id):
            raise ValueError()
        task["args"] = args
        task["result"] = json.loads(task["result"] or "null")
    elif not intake or binding is _UNBOUND:
        raise ValueError()
    if not intake and (not current_db(db, owner, event) or event_serial(db, owner, event) is None):
        raise ValueError()
    transport, sent_at = _route(row, binding)
    result.update(
        task=task,
        binding=binding,
        transport=transport,
        sent_at=sent_at,
        serial=event_serial(db, owner, event),
    )
    return result


def _account(owner, row):
    return {
        "id": owner,
        "epoch": row["epoch"],
        "timezone": row["timezone"],
        "preferences": json.loads(row["preferences"]),
    }


def _earliest(row):
    return min(row["sent_at"], row["created"])


def _previous(db, owner, row, *, intake=False):
    if row["prior_message_id"] is None:
        raise ValueError()
    bound = min(row["id"] - 1, row["prior_message_id"])
    previous = db.execute(
        "SELECT event_id FROM messages WHERE account_id=? AND role='user' AND id<=? ORDER BY id DESC LIMIT 1",
        (owner, bound),
    ).fetchone()
    if previous is None:
        raise ValueError()
    result = _row(db, owner, previous[0], binding=row["binding"])
    if (
        result["transport"] != row["transport"]
        or result["created"] > _earliest(row)
        or (not intake and result["serial"] != row["serial"])
    ):
        raise ValueError()
    # Never jump over another journaled conversation turn. Complete delivery
    # evidence may arrive later; it still must predate owner's authored answer.
    message = db.execute(
        "SELECT id,created,content FROM messages WHERE account_id=? AND event_id=? AND role='assistant'",
        (owner, result["task"]["id"]),
    ).fetchone()
    if (
        message is None
        or message["id"] > bound
        or message["created"] > _earliest(row)
        or db.execute(
            "SELECT 1 FROM messages WHERE account_id=? AND id>? AND id<=?", (owner, message["id"], bound)
        ).fetchone()
    ):
        raise ValueError()
    result["assistant"] = dict(message)
    return result


def _receipt_id(db, owner, prior, row, result):
    part_id = row["id"]
    if prior["transport"] == "bandwidth":
        receipt = result.get("external_id")
        if (
            type(receipt) is not str
            or not receipt
            or not db.execute(
                "SELECT 1 FROM activity WHERE account_id=? AND task_id=? AND event='provider-boundary' "
                "AND json_extract(detail,'$.provider')='bandwidth' AND json_extract(detail,'$.phase')='terminal-applied' "
                "AND json_extract(detail,'$.delivery')='delivered' AND json_extract(detail,'$.attempt')=?",
                (owner, part_id, row["attempts"]),
            ).fetchone()
        ):
            raise ValueError()
    else:
        if (
            result.get("transport") != prior["transport"]
            or result.get("dispatch_id") != part_id
            or type(row["native_message_id"]) is not str
            or not row["native_message_id"]
        ):
            raise ValueError()
        receipt = row["native_message_id"]
        if result.get("provider_message_id") != receipt:
            raise ValueError()
        if prior["transport"] == "iMessage" and (
            not row["imessage_native_required"]
            or not re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", receipt)
        ):
            raise ValueError()
    return receipt


def _delivery(db, owner, prior, reply, before, *, status=False):
    task = prior["task"]
    if (
        task is None
        or task["state"] != "verified"
        or type(task["result"]) is not dict
        or task["result"].get("reply") != reply
        or prior["assistant"]["content"] != reply
    ):
        raise ValueError()
    # Status replies use the literal-ASCII transport policy, exactly matching
    # Store._enqueue_reply. Never treat a submitted/accepted message as seen.
    bodies = (
        bandwidth_sms_parts(reply, literal_ascii=status) if prior["transport"] == "bandwidth" else [reply]
    )
    key = task["id"] + ":reply:0"
    expected = [
        identity(owner, "sms", key) if i == 0 else identity(owner, "sms", key, "part", i)
        for i in range(len(bodies))
    ]
    rows = db.execute(
        "SELECT * FROM tasks WHERE account_id=? AND kind='sms' AND parent=?", (owner, task["id"])
    ).fetchall()
    delivered = {
        r["id"]: r
        for r in rows
        if r["stage"] == "issuing"
        or r["state"] in {"delivered", "submitted", "uncertain", "running", "waiting", "undelivered"}
    }
    if set(delivered) != set(expected):
        raise ValueError()
    proofs = []
    for i, (part_id, body) in enumerate(zip(expected, bodies)):
        row = delivered[part_id]
        args = json.loads(row["args"])
        result = json.loads(row["result"] or "null")
        if (
            row["epoch"] != prior["epoch"]
            or row["state"] != "delivered"
            or row["stage"] != "issuing"
            or row["sms_previous"] != (expected[i - 1] if i else None)
            or args.get("body") != body
            or args.get("messages_binding") != prior["binding"]
            or (status and args.get("status_reply_digest") != _digest(reply))
            or row["sms_review_action"] is not None
            or not current_db(db, owner, part_id)
            or type(result) is not dict
            or result.get("delivery") != "delivered"
        ):
            raise ValueError()
        at = parse_provider_time(result.get("retrieved_at"))
        if at is None or not row["created"] <= at < before or (proofs and at < proofs[-1][1]):
            raise ValueError()
        receipt = _receipt_id(db, owner, prior, row, result)
        proofs.append([part_id, at, receipt, _digest(body)])
    if len({p[2] for p in proofs}) != len(proofs):
        raise ValueError()
    return exact._hash(proofs), max(p[1] for p in proofs)


def _carrier_source(db, owner, row, task, origin, now, require_fresh):
    """Exact carrier reviewed availability with signed explicit approval."""
    action = task["id"]
    env = task["args"]
    request = _row(db, owner, origin, binding=row["binding"])
    if (
        request["serial"] != row["serial"]
        or request["transport"] != row["transport"]
        or task["parent"] != request["task"]["id"]
        or request["task"]["state"] != "verified"
        or request["task"]["result"].get("action") != action
        or env.get("messages_binding") != row["binding"]
        or task["approval_binding"] != row["binding"]
        or task["action_digest"] != _action_digest(owner, action, env)
        or (
            env.get("calendar_plan") is not None
            and not review_valid(db, owner, action, env["name"], env["arguments"])
        )
    ):
        raise ValueError()
    audits = db.execute(
        "SELECT created,detail FROM activity WHERE account_id=? AND task_id=? AND event='verified'",
        (owner, action),
    ).fetchall()
    if len(audits) != 1 or audits[0]["detail"] != encode({"error": None}):
        raise ValueError()
    completed = audits[0]["created"]
    approvals = db.execute(
        "SELECT event_id FROM messages WHERE account_id=? AND role='user' AND upper(content)=? AND created BETWEEN ? AND ?",
        (owner, "APPROVE " + action.upper(), task["created"], completed),
    ).fetchall()
    good = []
    for approval in approvals:
        try:
            a = _row(db, owner, approval[0], binding=row["binding"])
            if (
                a["serial"] == row["serial"]
                and a["transport"] == row["transport"]
                and a["task"]["state"] == "verified"
                and a["task"]["result"].get("presentation", {}).get("approval_for") == action
            ):
                good.append(a)
        except exact._ERRORS:
            pass
    if len(good) != 1 or task["approved_until"] is None or completed > task["approved_until"]:
        raise ValueError()
    approval = good[0]
    parts = db.execute(
        "SELECT * FROM tasks WHERE account_id=? AND kind='sms' AND sms_review_action=?", (owner, action)
    ).fetchall()
    if not parts:
        raise ValueError()
    original_review = request["task"]["result"].get("reply")
    if not isinstance(original_review, str) or not any(
        original_review
        == review_text(
            env["name"], env["arguments"], action, False, {"communication": {"wording_profile": profile}}
        )
        for profile in ("butler", "friend", "robotic")
    ):
        raise ValueError()
    bodies = (
        bandwidth_sms_parts(original_review) if request["transport"] == "bandwidth" else [original_review]
    )
    key = request["task"]["id"] + ":reply"
    expected = [
        identity(owner, "sms", key) if i == 0 else identity(owner, "sms", key, "part", i)
        for i in range(len(bodies))
    ]
    if set(expected) != {part["id"] for part in parts}:
        raise ValueError()
    review_proof = []
    by_id = {part["id"]: part for part in parts}
    for i, (part_id, body) in enumerate(zip(expected, bodies)):
        part = by_id[part_id]
        args = json.loads(part["args"])
        result = json.loads(part["result"] or "null")
        at = parse_provider_time(result.get("retrieved_at")) if type(result) is dict else None
        if (
            part["epoch"] != row["epoch"]
            or part["state"] != "delivered"
            or part["stage"] != "issuing"
            or part["sms_previous"] != (expected[i - 1] if i else None)
            or part["parent"] != action
            or args.get("body") != body
            or args.get("messages_binding") != row["binding"]
            or result.get("delivery") != "delivered"
            or at is None
            or not part["created"] <= at < _earliest(approval)
            or (review_proof and at < review_proof[-1][1])
            or not current_db(db, owner, part_id)
        ):
            raise ValueError()
        receipt = _receipt_id(db, owner, row, part, result)
        review_proof.append([part_id, at, receipt, _digest(body)])
    if len({p[2] for p in review_proof}) != len(review_proof):
        raise ValueError()
    _, _, observed, openings = calendar_open_times.open_intervals(
        task["result"], env["arguments"], created=task["created"], now=now
    )
    if not _earliest(approval) <= observed.timestamp() <= completed <= now or (
        require_fresh and not 0 <= now - observed.timestamp() < exact.FRESH_SECONDS
    ):
        raise ValueError()
    source_digest = exact._hash(
        [
            VERSION,
            owner,
            row["epoch"],
            action,
            task["created"],
            task["action_digest"],
            origin,
            request["digest"],
            approval["event_id"],
            approval["digest"],
            completed,
            sorted(review_proof),
            task["result"],
            row["timezone"],
        ]
    )
    return {
        "source_action_id": action,
        "source_digest": source_digest,
        "timezone": row["timezone"],
        "observed": observed,
        "expires_at": observed.timestamp() + exact.FRESH_SECONDS,
        "openings": openings,
    }


def _source(db, owner, row, action, now, require_fresh=True):
    task = _visible_task(db, _account(owner, row), action)
    if (
        task is None
        or task["state"] != "verified"
        or task["stage"] == "erased"
        or task["error"] is not None
        or task["held_for_revision"]
        or task["cancellation_requested"]
        or latest_target(db, owner, action) != action
        or task["args"].get("name") != "calendar.availability"
        or private_action(db, owner, action)
    ):
        raise ValueError()
    links = db.execute(
        "SELECT event_id FROM owner_action_links WHERE account_id=? AND action_id=?", (owner, action)
    ).fetchall()
    if len(links) != 1 or event_serial(db, owner, links[0][0]) != row["serial"]:
        raise ValueError()
    marker = task["args"].get("local_review")
    if type(marker) is dict:
        source = exact._source(db, owner, action, marker.get("session_id"), now, require_fresh=require_fresh)
        if source is None:
            raise ValueError()
    else:
        source = _carrier_source(db, owner, row, task, links[0][0], now, require_fresh)
    return source, task


def _display(db, owner, prior, offer, now, require_fresh):
    if not calendar_open_times.recognizes(prior["content"]) or prior["task"]["state"] != "verified":
        raise ValueError()
    task = prior["task"]
    saved = task["result"]
    status = saved.get("presentation", {}).get("work_status", {})
    action = status.get("task_id")
    captured = parse_provider_time(status.get("as_of"))
    if (
        status.get("version") != STATUS_VERSION
        or status.get("resolution") != "saved-open-times"
        or status.get("state") != "verified"
        or captured is None
        or not prior["created"] <= captured <= prior["assistant"]["created"] <= _earliest(offer)
        or (calendar_open_times.explicit_id(prior["content"]) not in (None, action))
    ):
        raise ValueError()
    if task["args"].get("status_target") != action:
        raise ValueError()
    source, action_task = _source(db, owner, prior, action, now, require_fresh)
    if (
        status.get("stage") != action_task["stage"]
        or parse_provider_time(status.get("receipt_retrieved_at")) != source["observed"].timestamp()
        or not 0 <= captured - source["observed"].timestamp() < exact.FRESH_SECONDS
    ):
        raise ValueError()
    windows = natural._opening_form(source, captured, 3)
    reply = saved.get("reply")
    profiles = []
    for profile in ("butler", "robotic", "friend"):
        rendered, _ = calendar_open_times.render(
            action_task["result"],
            action_task["args"]["arguments"],
            created=action_task["created"],
            now=captured,
            zone_name=prior["timezone"],
            profile=profile,
            spoken=False,
            limit=3,
        )
        if reply == rendered:
            profiles.append(profile)
    if len(profiles) != 1:
        raise ValueError()
    delivered, at = _delivery(db, owner, prior, reply, _earliest(offer), status=True)
    if not captured <= at:
        raise ValueError()
    proof = {
        "version": VERSION,
        "source_action_id": action,
        "availability_digest": source["source_digest"],
        "display_event_id": prior["event_id"],
        "reply_digest": _digest(reply),
        "delivery_digest": delivered,
        "captured_at": captured,
        "profile": profiles[0],
        "count": len(windows),
    }
    return source, windows, proof


def _question(name, profile):
    return (
        render_event(
            "mail_recipient_address", name + "?", {"communication": {"wording_profile": profile}}, "sms"
        )
        + " I'll use it only for this Calendar offer review."
    )


def answer_lane(db, owner, event_id, now, *, binding=_UNBOUND, text=None, require_fresh=False):
    """Fence literal address only if the immediately preceding text was our question.

    At intake, the current conversation task does not yet exist. Structural
    recognition intentionally survives expired/undelivered question evidence;
    full proof fails closed instead of allowing an unrelated model mail action.
    """
    try:
        if text is None:
            row = db.execute(
                "SELECT content FROM messages WHERE account_id=? AND event_id=? AND role='user'",
                (owner, event_id),
            ).fetchone()
            text = row[0] if row else None
        if not natural.answer_recognizes(text):
            return False
        row = _row(db, owner, event_id, binding=binding, intake=True)
        if row["prior_message_id"] is None:
            return False
        p = db.execute(
            "SELECT event_id FROM messages WHERE account_id=? AND role='user' AND id<=? AND id<? ORDER BY id DESC LIMIT 1",
            (owner, row["prior_message_id"], row["id"]),
        ).fetchone()
        if not p:
            return False
        previous = _row(db, owner, p[0], binding=row["binding"])
        proof = previous["task"]["result"].get("presentation", {}).get(QUESTION)
        return type(proof) is dict and proof.get("version") == VERSION
    except exact._ERRORS:
        return False


def _resolve(db, owner, event_id, now, require_fresh=True):
    row = _row(db, owner, event_id)
    if not row["created"] <= now:
        raise ValueError()
    intent = natural.intent(row["content"])
    answer = natural.answer_address(row["content"]) if intent is None else None
    previous = _previous(db, owner, row)
    question_id = None
    if answer is not None:
        q = previous["task"]["result"].get("presentation", {}).get(QUESTION)
        if type(q) is not dict or q.get("version") != VERSION:
            raise ValueError()
        question_id = previous["event_id"]
        req = natural.intent(previous["content"])
        if req is None or req.address:
            raise ValueError()
        display = _previous(db, owner, previous)
        source, windows, display_proof = _display(db, owner, display, previous, now, require_fresh)
        expected = {
            "version": VERSION,
            "display_event_id": display["event_id"],
            "display_digest": exact._hash(display_proof),
            "selection": req.selection,
            "profile": q.get("profile"),
            "reply_digest": _digest(_question(req.recipient, q.get("profile"))),
        }
        if q != expected or not natural._matches(req.selection, len(windows)):
            raise ValueError()
        question_delivery, _ = _delivery(
            db, owner, previous, _question(req.recipient, q["profile"]), _earliest(row)
        )
        address = answer
        contact = None
    else:
        if intent is None:
            raise ValueError()
        display = previous
        source, windows, display_proof = _display(db, owner, display, row, now, require_fresh)
        if not natural._matches(intent.selection, len(windows)):
            raise ValueError()
        question_delivery = None
        contact = None
        if intent.address:
            address = intent.recipient
        else:
            contact = natural._contact(db, owner, intent.recipient, now, row["created"])
            if contact is None:
                profile = effective_profile(_account(owner, row)["preferences"], "sms")
                reply = _question(intent.recipient, profile)
                return reply, {
                    "version": VERSION,
                    "display_event_id": display["event_id"],
                    "display_digest": exact._hash(display_proof),
                    "selection": intent.selection,
                    "profile": profile,
                    "reply_digest": _digest(reply),
                }
            address = contact["address"]
    if not 0 <= _earliest(row) - source["observed"].timestamp() < exact.FRESH_SECONDS:
        raise ValueError()
    expiry = min(
        source["expires_at"],
        *(exact._local_instant(w["start"], exact._zone(row["timezone"])).timestamp() for w in windows),
    )
    if require_fresh and now >= expiry:
        raise ValueError()
    form = exact._form(
        {
            "source_action_id": source["source_action_id"],
            "source_digest": source["source_digest"],
            "timezone": row["timezone"],
            "windows": windows,
            "to": address,
        }
    )
    args = exact._payload(source, form, row["created"])
    metadata = {
        "version": VERSION,
        "account_id": owner,
        "source_event_id": event_id,
        "source_created": row["created"],
        "source_timezone": row["timezone"],
        "source_digest": row["digest"],
        "availability_action_id": source["source_action_id"],
        "availability_digest": source["source_digest"],
        "payload_digest": digest(exact.OPERATION, args),
        "expires_at": expiry,
        "display_event_id": display["event_id"],
        "display_digest": exact._hash(display_proof),
        "question_event_id": question_id,
        "question_delivery_digest": question_delivery,
        "contact": {"alias_key": contact["alias_key"], "revision": contact["revision"]} if contact else None,
        "binding": row["binding"],
        "transport": row["transport"],
    }
    return args, metadata


def proof(db, owner, event_id, now, *, require_fresh=True):
    try:
        args, metadata = _resolve(db, owner, event_id, now, require_fresh)
        if type(args) is not dict:
            raise ValueError()
        return args, metadata
    except exact._ERRORS as e:
        raise ProviderError("calendar-offer-text-unavailable") from e


def source_current(db, owner, event_id, name, args, metadata, now, *, require_fresh=True):
    try:
        return (
            name == exact.OPERATION
            and type(metadata) is dict
            and proof(db, owner, event_id, now, require_fresh=require_fresh) == (args, metadata)
        )
    except ProviderError:
        return False


def respond(store, account, task, *, now=None):
    """Host helper: only an exact delivered context can prepare an offer."""
    text = task["args"].get("text")
    now = store.clock() if now is None else now
    if (
        not natural.recognizes(text)
        and not natural.requires_clarification(text)
        and not natural.answer_recognizes(text)
    ):
        return None
    if natural.requires_clarification(text):
        return {"reply": natural.clarification_reply(), "args": None, "metadata": None, "presentation": None}
    try:
        with store.read_db() as db:
            event = task["args"]["event_id"]
            if not natural.recognizes(text) and not answer_lane(db, account["id"], event, now, text=text):
                return None
            row = _row(db, account["id"], event)
            if row["task"]["id"] != task["id"] or row["binding"] != task["args"].get("messages_binding"):
                raise ValueError()
            args, meta = _resolve(db, account["id"], event, now)
            if type(args) is str:
                return {"reply": args, "args": None, "metadata": None, "presentation": {QUESTION: meta}}
            if exact.unresolved_same(db, account["id"], args, meta["availability_action_id"]):
                return {
                    "reply": "That exact offer already has a saved review or outcome. Check its status. Nothing was sent again.",
                    "args": None,
                    "metadata": None,
                    "presentation": None,
                }
            return {"reply": None, "args": args, "metadata": meta, "presentation": None}
    except exact._ERRORS:
        return {"reply": ERROR, "args": None, "metadata": None, "presentation": None}
