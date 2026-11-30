"""Natural literal Gmail reply after a positively displayed exact reviewed inbox read.

Only the immediately preceding owner turn in the same normal Studio session and
active conversation focus may supply the source. This is display evidence, not
proof of reading, hearing, consent, or approval.
"""

from hashlib import sha256
import json
import re

from .contracts import ProviderError
from .store import encode
from .studio_conversation_focus import current_serial, event_serial

_LANE = re.compile(
    r"^\s*(?:please,? +)?(?:(?:can|could|would) you +(?:please +)?)?"
    r"(?:reply|respond) +to +(?:that|this|the) +(?:email|message)\b",
    re.IGNORECASE,
)
_AMBIGUOUS = re.compile(
    r"^\s*(?:please,? +)?(?:(?:can|could|would) you +(?:please +)?)?"
    r"(?:reply +all\b|(?:reply|respond) +to +(?:those|these|the) +(?:emails|messages)\b)",
    re.IGNORECASE,
)
_LITERAL = re.compile(r"^ +with: ?([\s\S]+)$", re.IGNORECASE)
_QUOTED = re.compile(r'^ +with +"([^"]+)"$', re.IGNORECASE | re.DOTALL)
VERSION = "studio-gmail-reply-display-v1"
EVENT = "gmail-read-displayed"


def recognizes(text):
    return type(text) is str and (_LANE.match(text) is not None or _AMBIGUOUS.match(text) is not None)


def literal_body(text):
    match = _LANE.match(text) if type(text) is str else None
    if match is None:
        raise ValueError()
    rest = text[match.end() :]
    match = _LITERAL.fullmatch(rest) or _QUOTED.fullmatch(rest)
    if match is None or not match[1].strip():
        raise ValueError()
    # A colon or one explicit pair of quotes separates the complete body from
    # the request. Everything within the body remains literal, never a tool cue.
    return match[1]


def _receipt_digest(db, owner, action_id):
    """The displayed read preview must be the exact deterministic receipt text."""
    from .receipts import render_receipt

    row = db.execute(
        "SELECT m.content,t.result,t.args,a.timezone FROM messages m "
        "JOIN tasks t ON t.account_id=m.account_id AND t.id=m.event_id "
        "JOIN accounts a ON a.id=t.account_id WHERE m.account_id=? AND m.event_id=? AND m.role='assistant'",
        (owner, action_id),
    ).fetchone()
    if row is None or type(row["content"]) is not str or not row["content"]:
        return None
    result, args = json.loads(row["result"]), json.loads(row["args"])
    if not any(
        row["content"]
        == render_receipt(
            "gmail.read",
            result,
            args["arguments"],
            profile=profile,
            timezone=row["timezone"],
            allow_fallback=False,
        )
        for profile in ("butler", "robotic", "friend")
    ):
        return None
    return sha256(row["content"].encode("utf-8")).hexdigest()


def _detail(source, marker, digest, focus, receipt_digest):
    return {
        "version": VERSION,
        "source_digest": source["source_digest"],
        "action_digest": digest,
        "receipt_digest": receipt_digest,
        "session_id": marker["session_id"],
        "event_id": marker["event_id"],
        "generation": marker["generation"],
        "focus": focus,
    }


def read_display_available(session):
    from .google import GMAIL_READ
    if not (session.local_review_enabled is True and not session.owner_offline and session._carrier_live is None
            and not session.crew_profile and getattr(session, "external_reviews_enabled", True)
            and session.pilot.connector is not None and session.pilot.local_token_store is not None
            and "gmail.read" in session.pilot.capabilities and session.store.google_connection_change(session.account_id) is None):
        return False
    status = session.pilot.local_token_store.status(session.account_id, timeout=0.05)
    return status.get("connected") is True and GMAIL_READ in status.get("scopes", [])


def _bound_source(session, db, task, scope):
    from .studio_gmail_reply import _source
    from .studio_tasks_create import _normal_scope

    marker = task.get("args", {}).get("local_review")
    owner = session.account_id
    if (
        not read_display_available(session)
        or not _normal_scope(session, db, scope)
        or type(marker) is not dict
        or marker
        != {"session_id": session.id, "event_id": session.event_id, "generation": session.generation}
        or task["args"].get("name") != "gmail.read"
        or task["state"] != "verified"
    ):
        return None
    focus = current_serial(db, owner)
    if event_serial(db, owner, marker["event_id"]) != focus:
        return None
    source = _source(db, owner, task["id"], session.id, session.store.clock())
    receipt_digest = _receipt_digest(db, owner, task["id"])
    if source is None or receipt_digest is None:
        return None
    return source, _detail(source, marker, task["action_digest"], focus, receipt_digest)


def display_offer(session, db, task):
    """Only the exact verified result of the current approved normal read turn."""
    from .studio_gmail_reply import _ERRORS

    try:
        scope = session.context_generation(db)
        bound = _bound_source(session, db, task, scope)
        if bound is None:
            return None
        source, detail = bound
        from .studio_gmail_reply import grant_ready as reply_ready
        from .gmail_calendar_event import grant_ready as calendar_ready
        return {
            "reply_available": reply_ready(session.pilot, session.account_id),
            "calendar_available": calendar_ready(session.pilot, session.account_id),
            "version": VERSION,
            "source_action_id": source["source_action_id"],
            "source_digest": source["source_digest"],
            "receipt_digest": detail["receipt_digest"],
            "recipient": source["recipient"],
            "subject": source["subject"],
            "expires_at": source["expires_at"],
            "generation": detail["generation"],
            "scope": scope,
        }
    except _ERRORS:
        return None


def acknowledge_display(session, *, action_id, digest, source_digest, receipt_digest, generation, scope):
    """Authenticate exact browser display ACK; no authority or provider request."""
    from .studio_gmail_reply import _ERRORS, _ID, _DIGEST, _match
    from .local_review import _row

    if (
        not _match(_ID, action_id)
        or not _match(_DIGEST, digest)
        or not _match(_DIGEST, source_digest)
        or not _match(_DIGEST, receipt_digest)
        or type(generation) is not int
        or type(scope) is not int
    ):
        return False
    try:
        with session.lock, session.store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if generation != session.generation:
                return False
            task = _row(session, db, action_id, require_turn=False)
            if task is None or task["action_digest"] != digest:
                return False
            bound = _bound_source(session, db, task, scope)
            if bound is None:
                return False
            source, detail = bound
            if source["source_digest"] != source_digest or detail["receipt_digest"] != receipt_digest:
                return False
            old = db.execute(
                "SELECT detail FROM activity WHERE account_id=? AND task_id=? AND event=?",
                (session.account_id, action_id, EVENT),
            ).fetchall()
            if old:
                return len(old) == 1 and old[0]["detail"] == encode(detail)
            db.execute(
                "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,?,?,?)",
                (session.account_id, action_id, EVENT, encode(detail), session.store.clock()),
            )
            return True
    except _ERRORS:
        return False


def context_for_turn(db, owner, event_id, now, *, require_fresh=True):
    """Resolve only the positively displayed exact read immediately before this turn."""
    from .calendar_offer_conversation import _row
    from .studio_gmail_reply import _source, _ERRORS

    try:
        row = _row(db, owner, event_id)
        if row is None or row["prior_message_id"] is None:
            raise ValueError()
        boundary = min(row["id"] - 1, row["prior_message_id"])
        prior_ref = db.execute(
            "SELECT event_id,id FROM messages WHERE account_id=? AND role='user' AND id<=? ORDER BY id DESC LIMIT 1",
            (owner, boundary),
        ).fetchone()
        if prior_ref is None:
            raise ValueError()
        prev_id = prior_ref["event_id"]
        prev = _row(db, owner, prev_id)
        if (
            prev is None
            or prev["session_id"] != row["session_id"]
            or prev["generation"] >= row["generation"]
            or not prev["action_id"]
            or event_serial(db, owner, prev_id) != event_serial(db, owner, event_id)
            or db.execute(
                "SELECT 1 FROM messages WHERE account_id=? AND id>? AND id<=? AND event_id NOT IN (?,?)",
                (owner, prior_ref["id"], boundary, prev_id, prev["action_id"]),
            ).fetchone()
        ):
            raise ValueError()
        action = prev["action_id"]
        source = _source(db, owner, action, row["session_id"], now, require_fresh=require_fresh)
        if source is None:
            raise ValueError()
        task = db.execute(
            "SELECT action_digest FROM tasks WHERE id=? AND account_id=?", (action, owner)
        ).fetchone()
        marker = {"session_id": prev["session_id"], "event_id": prev_id, "generation": prev["generation"]}
        receipt_digest = _receipt_digest(db, owner, action)
        if receipt_digest is None:
            raise ValueError()
        detail = _detail(
            source, marker, task["action_digest"], event_serial(db, owner, prev_id), receipt_digest
        )
        receipt = db.execute(
            "SELECT detail,created FROM activity WHERE account_id=? AND task_id=? AND event=?",
            (owner, action, EVENT),
        ).fetchall()
        verified = db.execute(
            "SELECT created FROM activity WHERE account_id=? AND task_id=? AND event='verified'",
            (owner, action),
        ).fetchall()
        if (
            len(receipt) != 1
            or receipt[0]["detail"] != encode(detail)
            or len(verified) != 1
            or not prev["created"] <= verified[0]["created"] <= receipt[0]["created"] <= row["created"] <= now
        ):
            raise ValueError()
        return (
            source,
            {
                "event_id": prev_id,
                "acknowledged_at": receipt[0]["created"],
                "focus": detail["focus"],
                "receipt_digest": receipt_digest,
            },
        )
    except _ERRORS:
        raise ProviderError("gmail-reply-source-display-unavailable") from None


def source_for_turn(db, owner, event_id, now, *, require_fresh=True):
    """The existing natural reply route additionally requires the exact owner body."""
    from .calendar_offer_conversation import _row
    from .studio_gmail_reply import _ERRORS

    try:
        row = _row(db, owner, event_id)
        if row is None:
            raise ValueError()
        body = literal_body(row["content"])
        source, presentation = context_for_turn(db, owner, event_id, now, require_fresh=require_fresh)
        return source, body, presentation
    except _ERRORS:
        raise ProviderError("gmail-reply-source-display-unavailable") from None
