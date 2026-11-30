"""Explicit owner-edited reply to a verified, current normal Studio Gmail read.

Preparation is local-only; the unchanged executor owns separate approval and send.
"""

from datetime import datetime
from email.utils import getaddresses
import json
import re
import time

from .contracts import ProviderError
from .google import (
    GMAIL_READ,
    GMAIL_SEND,
    _reject_json_constant,
    _unique_json_object,
    validate_mail_destination,
)
from .presence import current_db, private_action
from .store import _action_digest, encode
from .studio_calendar_offer import _ERRORS, _ID, _DIGEST, _match, _timestamp, _hash, _source_row

VERSION = "studio-gmail-reply-v1"
OPERATION = "gmail.reply"
PREFIX = "Reply to saved Gmail message from exact form "
FRESH_SECONDS = 900
_IDENTITY = re.compile(r"[A-Za-z0-9_-]{1,64}\Z")
_ANCHOR = re.compile(r"<[^<>\s]{1,500}>\Z")
_KEYS = {"source_action_id", "source_digest", "body"}


def exact_form(text):
    return type(text) is str and (text == PREFIX.rstrip() or text.startswith(PREFIX))


def recognizes(text):
    from .gmail_reply_conversation import recognizes as contextual

    return exact_form(text) or contextual(text)


def command(form):
    if (
        type(form) is not dict
        or set(form) != _KEYS
        or not _match(_ID, form["source_action_id"])
        or not _match(_DIGEST, form["source_digest"])
        or type(form["body"]) is not str
        or not form["body"].strip()
        or len(form["body"].encode("utf-8")) > 750
        or any(ord(c) < 32 and c not in "\n\t" for c in form["body"])
    ):
        raise ProviderError("invalid-gmail-reply-form")
    return PREFIX + json.dumps(
        {k: form[k] for k in ("source_action_id", "source_digest", "body")},
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    )


def parse(text):
    if not exact_form(text) or len(text) > 1800:
        raise ProviderError("invalid-gmail-reply-form")
    form = json.loads(
        text[len(PREFIX) :], object_pairs_hook=_unique_json_object, parse_constant=_reject_json_constant
    )
    if text != command(form):
        raise ProviderError("invalid-gmail-reply-form")
    return form


def _source(db, owner, action, session_id, now, *, require_fresh=True):
    """Only the exact previously reviewed, current, same normal Studio session."""
    from .local_review import _turn_matches
    from .revisions import latest_target
    from .work_status import _visible_task

    if not _match(_ID, action) or not _match(_ID, session_id) or not _timestamp(now):
        return None
    row = db.execute(
        "SELECT a.id,a.epoch,a.timezone FROM accounts a JOIN local_voice_sessions s "
        "ON s.account_id=a.id AND s.epoch=a.epoch JOIN studio_session_origins o ON o.session_id=s.id "
        "WHERE a.id=? AND s.id=? AND a.enabled=1 AND a.provisioned=1 AND a.sms_provider!='local' "
        "AND o.mode='normal' "
        "AND NOT EXISTS(SELECT 1 FROM google_connection_changes g WHERE g.account_id=a.id) "
        "AND NOT EXISTS(SELECT 1 FROM company_state c WHERE c.account_id=a.id AND (c.enabled OR c.muted))",
        (owner, session_id),
    ).fetchone()
    if row is None:
        return None
    account = dict(row)
    task = _visible_task(db, account, action)
    if (
        task is None
        or task["state"] != "verified"
        or task["stage"] == "erased"
        or task["error"] is not None
        or task["approval_binding"] is not None
        or task["held_for_revision"]
        or task["cancellation_requested"]
        or latest_target(db, owner, action) != action
        or type(task["args"]) is not dict
        or task["args"].get("name") != "gmail.read"
        or task["args"].get("approval_required") is not True
        or "messages_binding" in task["args"]
        or private_action(db, owner, action)
    ):
        return None
    envelope = task["args"]
    marker = envelope.get("local_review")
    if (
        type(marker) is not dict
        or marker.get("session_id") != session_id
        or task["action_digest"] != _action_digest(owner, action, envelope)
        or not _turn_matches(db, owner, action, marker, now, require_live_turn=False)
    ):
        return None
    # The current action must have one positive original owner source and an
    # exact local approval. A matching digest on an unlinked row is insufficient.
    links = db.execute(
        "SELECT l.event_id,m.content,n.event_id AS normal_event FROM owner_action_links l LEFT JOIN messages m "
        "ON m.account_id=l.account_id AND m.event_id=l.event_id AND m.role='user' "
        "LEFT JOIN normal_turns n ON n.account_id=m.account_id AND n.event_id=m.event_id "
        "WHERE l.account_id=? AND l.action_id=?",
        (owner, action),
    ).fetchall()
    verified_audit = db.execute(
        "SELECT created,detail FROM activity WHERE account_id=? AND task_id=? AND event='verified'",
        (owner, action),
    ).fetchall()
    if (
        len(links) != 1
        or links[0]["event_id"] != marker["event_id"]
        or links[0]["normal_event"] != marker["event_id"]
        or type(links[0]["content"]) is not str
        or not current_db(db, owner, marker["event_id"])
        or not db.execute(
            "SELECT 1 FROM activity WHERE account_id=? AND task_id=? AND event='channel-proposal' AND detail=?",
            (owner, action, encode({"source": "local-browser", "event_id": marker["event_id"]})),
        ).fetchone()
        or not db.execute(
            "SELECT 1 FROM activity WHERE account_id=? AND task_id=? AND event='local-review-approved' AND detail=?",
            (owner, action, encode({"digest": task["action_digest"], "source": marker})),
        ).fetchone()
        or len(verified_audit) != 1
        or verified_audit[0]["detail"] != encode({"error": None})
        or not _timestamp(verified_audit[0]["created"])
    ):
        return None

    result = task["result"]
    if (
        type(result) is not dict
        or result.get("provider") != "google"
        or result.get("operation") != "gmail.read"
        or result.get("verified") is not True
        or type(result.get("data")) is not dict
    ):
        return None
    data = result["data"]
    message = data.get("message")
    if (
        type(message) is not dict
        or data.get("coverage") != "complete"
        or message.get("coverage") != "complete"
        or message.get("status") != "gmail-message"
        or data.get("untrusted_content") is not True
        or data.get("attachments_retrieved") is not False
        or not _match(_IDENTITY, message.get("id"))
        or not _match(_IDENTITY, message.get("thread_id"))
        or message["id"] != result.get("external_id")
        or envelope["arguments"] != {"message_id": message["id"]}
        or not _match(_DIGEST, message.get("resource_sha256"))
        or type(message.get("headers")) is not list
    ):
        return None
    observed = datetime.fromisoformat(result["retrieved_at"].replace("Z", "+00:00"))
    if observed.tzinfo is None:
        return None
    stamp = observed.timestamp()
    if not task["created"] <= stamp <= verified_audit[0]["created"] <= now:
        return None
    if require_fresh and now - stamp >= FRESH_SECONDS:
        return None
    headers = {}
    for item in message["headers"]:
        key = item["name"].lower()
        if key in {"from", "reply-to", "subject", "message-id", "references"}:
            if key in headers or type(item["value"]) is not str:
                return None
            headers[key] = item["value"]
    addresses = getaddresses([headers.get("reply-to", headers.get("from", ""))])
    if len(addresses) != 1:
        return None
    to = addresses[0][1]
    validate_mail_destination(OPERATION, {"to": to})
    subject = headers.get("subject")
    anchor = headers.get("message-id")
    references = headers.get("references", "").strip()
    if (
        type(subject) is not str
        or not subject.strip()
        or len(subject) > 200
        or "\n" in subject
        or "\r" in subject
        or not _match(_ANCHOR, anchor)
        or (references and not re.fullmatch(r"(?:<[^<>\s]{1,500}>\s*)+", references))
    ):
        return None
    source_digest = _hash(
        [
            VERSION,
            owner,
            account["epoch"],
            action,
            session_id,
            task["created"],
            task["action_digest"],
            verified_audit[0]["created"],
            links[0]["content"],
            result,
        ]
    )
    return {
        "version": VERSION,
        "source_action_id": action,
        "source_digest": source_digest,
        "recipient": to,
        "subject": subject,
        "observed_at": observed.isoformat(),
        "expires_at": stamp + FRESH_SECONDS,
        "message_id": message["id"],
        "thread_id": message["thread_id"],
        "anchor": anchor,
        "references": references,
    }


def proof(db, owner, event_id, now, *, require_fresh=True):
    try:
        row = _source_row(db, owner, event_id)
        if row is None or not _timestamp(now) or not _timestamp(row["created"]) or now < row["created"]:
            raise ValueError()
        presentation = None
        if exact_form(row["content"]):
            form = parse(row["content"])
            source = _source(
                db, owner, form["source_action_id"], row["session_id"], now, require_fresh=require_fresh
            )
            if source is None or source["source_digest"] != form["source_digest"]:
                raise ValueError()
        else:
            from .gmail_reply_conversation import source_for_turn

            source, body, presentation = source_for_turn(
                db, owner, event_id, now, require_fresh=require_fresh
            )
            form = {
                "source_action_id": source["source_action_id"],
                "source_digest": source["source_digest"],
                "body": body,
            }
            command(form)  # Same literal body and byte/control bounds as the form.

        observed = datetime.fromisoformat(source["observed_at"]).timestamp()
        if not observed <= row["created"] < source["expires_at"]:
            raise ValueError()
        args = {
            "message_id": source["message_id"],
            "to": source["recipient"],
            "subject": source["subject"],
            "body": form["body"],
        }
        if len(OPERATION + encode(args)) > 1000:
            raise ValueError()
        metadata = {
            "version": VERSION,
            "account_id": owner,
            "source_event_id": event_id,
            "source_action_id": source["source_action_id"],
            "source_digest": source["source_digest"],
            "expires_at": source["expires_at"],
            "source_identity_digest": _hash([source["thread_id"], source["anchor"], source["references"]]),
            **({"natural_display": presentation} if presentation is not None else {}),
        }
        return args, metadata
    except _ERRORS:
        raise ProviderError("gmail-reply-source-invalid") from None


def source_current(db, owner, event_id, name, args, metadata, now, *, require_fresh=True):
    try:
        return (
            name == OPERATION
            and type(metadata) is dict
            and proof(db, owner, event_id, now, require_fresh=require_fresh) == (args, metadata)
        )
    except _ERRORS:
        return False


def unresolved_same(db, owner, args):
    return (
        db.execute(
            "SELECT 1 FROM tasks WHERE account_id=? AND kind='action' AND json_extract(args,'$.name')=? "
            "AND json_extract(args,'$.arguments.message_id')=? AND json_extract(args,'$.arguments.to')=? "
            "AND json_extract(args,'$.arguments.subject')=? AND json_extract(args,'$.arguments.body')=? "
            "AND (state IN ('proposed','waiting','running','uncertain','verified') OR stage='issuing') LIMIT 1",
            (owner, OPERATION, args["message_id"], args["to"], args["subject"], args["body"]),
        ).fetchone()
        is not None
    )


def grant_ready(pilot, owner):
    try:
        if (
            pilot.connector is None
            or pilot.local_token_store is None
            or pilot.owner_offline
            or OPERATION not in pilot.capabilities
            or "gmail.read" not in pilot.capabilities
            or pilot.store.google_connection_change(owner) is not None
        ):
            return False
        status = pilot.local_token_store.status(owner, timeout=0.05)
        return status.get("connected") is True and {GMAIL_READ, GMAIL_SEND} <= set(status.get("scopes", []))
    except _ERRORS:
        return False


def available(session):
    return (
        session is not None
        and session.local_review_enabled is True
        and not session.owner_offline
        and session._carrier_live is None
        and not session.crew_profile
        and getattr(session, "external_reviews_enabled", True)
        and grant_ready(session.pilot, session.account_id)
    )


def reply_preview(session, scope, generation, source_action_id):
    from .studio_tasks_create import _normal_scope

    try:
        with session.lock:
            if (
                not available(session)
                or type(generation) is not int
                or generation != session.generation
                or session.busy
                or session.listening_context is not None
            ):
                return None
            with session.store.read_db() as db:
                if not _normal_scope(session, db, scope):
                    return None
                source = _source(db, session.account_id, source_action_id, session.id, session.store.clock())
                if source:
                    return {
                        k: source[k]
                        for k in (
                            "version",
                            "source_action_id",
                            "source_digest",
                            "recipient",
                            "subject",
                            "observed_at",
                            "expires_at",
                        )
                    }
    except _ERRORS:
        return None


def respond_exact(session, account, text, event_id, current, *, timings=None):
    if not recognizes(text):
        return None
    if not available(session) or not current():
        return (
            "Open the verified Gmail message in your normal connected Studio session. Nothing was sent.",
            None,
        )
    from .studio_tasks_create import _normal_scope
    from .voice_conversation import _propose_review

    store, owner = session.store, session.account_id
    try:
        with store.read_db() as db:
            scope = session.context_generation(db)
            row = _source_row(db, owner, event_id)
            if not _normal_scope(session, db, scope) or row is None or row["content"] != text:
                raise ValueError()
            if not exact_form(text):
                from .studio_conversation_focus import current_serial, event_serial

                if event_serial(db, owner, event_id) != current_serial(db, owner):
                    raise ValueError()
            args, metadata = proof(db, owner, event_id, store.clock())
            if unresolved_same(db, owner, args):
                return (
                    "That exact reply already has a review or recorded outcome. Check Activity before trying again.",
                    None,
                )
    except _ERRORS:
        if not exact_form(text):
            return (
                'I need the exact recently displayed Gmail message and your literal reply. Open that verified message in Activity, or read it again and say "Reply to that email with: ...". Nothing was sent.',
                None,
            )
        return "That saved Gmail message is no longer current. Please open it again. Nothing was sent.", None

    def exact_current():
        if not current() or not available(session):
            return False
        with store.read_db() as db:
            if not exact_form(text):
                from .studio_conversation_focus import current_serial, event_serial

                if event_serial(db, owner, event_id) != current_serial(db, owner):
                    return False
            return _normal_scope(session, db, scope) and source_current(
                db, owner, event_id, OPERATION, args, metadata, store.clock()
            )

    started = time.monotonic()
    action, route = _propose_review(
        session.pilot,
        account,
        event_id,
        OPERATION,
        args,
        current=exact_current,
        local_review=True,
        gmail_reply_source=metadata,
    )
    if timings is not None:
        timings.update(
            model_ms=0.0,
            proposal_ms=(time.monotonic() - started) * 1000,
            planning_path="exact-owner-gmail-reply-form"
            if exact_form(text)
            else "displayed-gmail-reply-followup",
            tool_state="not-dispatched",
        )
    if not action or route != "LOCAL":
        return "That exact reply review is no longer available. Nothing was sent.", None
    return (
        "Review the exact recipient, original subject and your reply below. Nothing has been sent yet.",
        action,
    )
