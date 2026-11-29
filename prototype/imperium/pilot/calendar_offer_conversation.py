"""Natural, receipt-bound Calendar offer lane. No model/provider/automatic send.

Only a positively acknowledged exact local saved-open-times reply in the same
normal Studio session may supply the complete windows. Store digests/references,
not duplicate Calendar or contact content. Ordinary exact Gmail review owns writes.
"""

from dataclasses import dataclass
from hashlib import sha256
import json
import re
import time

from . import calendar_open_times, contacts, studio_calendar_offer as exact
from .calendar_plan import digest
from .contracts import ProviderError
from .google import validate_mail_destination
from .presence import current_db
from .privacy import blocked
from .profiles import effective_profile, render_event, validate_communication
from .store import encode

VERSION = "studio-calendar-offer-conversation-v1"
SCHEMA = """
CREATE TABLE IF NOT EXISTS calendar_offer_conversation_receipts (
 account_id TEXT NOT NULL REFERENCES accounts(id), event_id TEXT NOT NULL,
 epoch INTEGER NOT NULL, proof TEXT NOT NULL, acknowledged REAL NOT NULL, PRIMARY KEY(account_id,event_id)
);
"""
_SELECT = r"both(?: (?:of (?:those|these|the))? ?(?:times|windows|openings))?|(?:those|these|the (?:open|available|free)) (?:times|windows|openings)|(?:that|this) (?:time|window|opening)"
_PREFIX = r"(?:please,? +)?(?:(?:can|could|would) you +(?:please +)?)?"
_DIRECT = re.compile(
    rf"{_PREFIX}(?:offer|email|send) +(?P<select>{_SELECT})(?: by email)? +to +(?P<recipient>.+)", re.I
)
_REVERSE = re.compile(
    rf"{_PREFIX}(?:email|send) +(?P<recipient>.+?) +(?P<select>{_SELECT})(?: by email)?", re.I
)
_REFER_FORWARD = re.compile(
    rf"{_PREFIX}(?:offer|email|send) +(?:{_SELECT})(?=$| +(?>by email|to|for|at|on|starting|with|and|then)\b)",
    re.I,
)
_REFER_REVERSE = re.compile(
    rf"{_PREFIX}(?:email|send) +[^\s<>]+(?: +[^\s<>]+){{0,3}}? +(?:{_SELECT})(?=$| +(?>by email|to|for|at|on|starting|with|and|then)\b)",
    re.I,
)
_ALIAS = re.compile(r"[^\W\d_]+(?:[.'’ -][^\W\d_]+){0,3}", re.UNICODE)
_MIXED = re.compile(
    r"\b(?:and|or|then|also|but|with|about|to|for|tell|ask|send|email|offer|book|create|cancel|check|change|instead|on|at|tomorrow|today|minutes?|hours?|please|weather)\b",
    re.I,
)
_EMAIL_ANSWER = re.compile(
    r"(?:(?:please +)?(?:use|i meant|i mean|the address is|it's|it is) +)?(?P<address>[^\s<>]+)", re.I
)
_ERROR = (
    "I couldn't match that offer to a complete recent Calendar answer in this conversation. "
    "Ask me to show the open times again, or choose exact times in Activity. Nothing was sent."
)


@dataclass(frozen=True)
class Intent:
    selection: str
    recipient: str
    address: bool


def _clean(text):
    if type(text) is not str or not 1 <= len(text) <= 400 or any(ch in text for ch in '\r\n\x00"`<>“”'):
        return None
    text = " ".join(text.strip().split())
    # Strip sentence punctuation only at the outside; an address is preserved
    # verbatim (without the terminal punctuation of the owner request).
    text = re.sub(r"[.!?]$", "", text)
    return re.sub(r",? +please$", "", text, flags=re.I).strip()


def _address(value):
    try:
        validate_mail_destination(exact.OPERATION, {"to": value})
        return value
    except ProviderError:
        return None


def intent(text):
    value = _clean(text)
    match = (_DIRECT.fullmatch(value) or _REVERSE.fullmatch(value)) if value else None
    if match is None:
        return None
    recipient = match["recipient"]
    selection = match["select"].casefold()
    kind = (
        "both"
        if selection.startswith("both")
        else "one"
        if selection.startswith(("that ", "this "))
        else "all"
    )
    address = _address(recipient)
    if address is not None:
        return Intent(kind, address, True)
    if _ALIAS.fullmatch(recipient) and len(recipient) <= 80 and not _MIXED.search(recipient):
        return Intent(kind, recipient, False)
    return None


def recognizes(text):
    return intent(text) is not None


def requires_clarification(text):
    """Fence a leading referential offer with unsupported exact selection.

    A mixed command may not silently become a general modeled Gmail proposal
    based on this context. Quoted/topic/discussion turns remain ordinary.
    """
    value = _clean(text)
    return bool(
        value and intent(text) is None and (_REFER_FORWARD.match(value) or _REFER_REVERSE.match(value))
    )


def clarification_reply():
    return (
        "Do you want to offer the full open windows, or specific meeting slots? "
        "For specific slots, choose exact start and end times in the saved Calendar result in Activity. "
        "Give me one recipient, and review the email separately. Nothing was sent."
    )


def answer_address(text):
    value = _clean(text)
    match = _EMAIL_ANSWER.fullmatch(value) if value else None
    return _address(match["address"]) if match else None


def answer_recognizes(text):
    return answer_address(text) is not None


def _reply_digest(reply):
    return sha256(reply.encode("utf8")).hexdigest()


def _focus_serial(db, owner, event):
    from .studio_conversation_focus import event_serial

    # Legacy pre-reset serial 0 may have no row; a reset-era normal turn always
    # carries its explicit bound serial. Compare the recorded serial, not the
    # *current* serial, at dispatch: a focus reset is not work cancellation.
    value = event_serial(db, owner, event)
    return 0 if value is None else value


def _row(db, owner, event_id, *, current_normal=True):
    if blocked(db, owner, event_id):
        return None
    row = db.execute(
        "SELECT m.id,m.content,m.created,m.intake_timezone,m.prior_message_id,a.timezone,a.epoch,"
        "a.preferences,t.session_id,t.generation,t.state,t.heard,t.action_id,s.expires "
        "FROM messages m JOIN accounts a ON a.id=m.account_id "
        "JOIN local_voice_turns t ON t.account_id=m.account_id AND t.event_id=m.event_id "
        "JOIN local_voice_sessions s ON s.id=t.session_id AND s.account_id=a.id AND s.epoch=a.epoch "
        "JOIN studio_session_origins o ON o.session_id=s.id AND o.mode='normal' "
        "WHERE m.account_id=? AND m.event_id=? AND m.role='user' AND a.enabled=1 AND a.provisioned=1 "
        "AND a.sms_provider!='local' AND NOT EXISTS(SELECT 1 FROM company_turns c "
        "WHERE c.account_id=a.id AND c.event_id=m.event_id) "
        "AND NOT EXISTS(SELECT 1 FROM company_state c WHERE c.account_id=a.id AND (c.enabled OR c.muted)) "
        "AND NOT EXISTS(SELECT 1 FROM google_connection_changes g WHERE g.account_id=a.id)",
        (owner, event_id),
    ).fetchone()
    if row is None or row["timezone"] != row["intake_timezone"]:
        return None
    if current_normal and (
        not current_db(db, owner, event_id)
        or not db.execute(
            "SELECT 1 FROM normal_turns WHERE account_id=? AND event_id=?", (owner, event_id)
        ).fetchone()
    ):
        return None
    return row


def _source(db, owner, row, action, now, *, require_fresh):
    source = exact._source(db, owner, action, row["session_id"], now, require_fresh=require_fresh)
    if source is None or source["timezone"] != row["timezone"]:
        raise ValueError()
    return source


def _account(owner, row):
    return {
        "id": owner,
        "epoch": row["epoch"],
        "timezone": row["timezone"],
        "preferences": json.loads(row["preferences"]),
    }


def _opening_form(source, presentation_time, limit):
    # The spoken renderer may explicitly say only a subset is shown. Neither
    # "both" nor "those" authorizes hidden windows. No part of an elapsed
    # interval or unannounced new duration can be selected.
    windows = source["openings"]
    if not 1 <= len(windows) <= limit or any(low.timestamp() <= presentation_time for low, _ in windows):
        raise ValueError()
    zone = exact._zone(source["timezone"])
    return [
        {"start": exact._local_string(low, zone), "end": exact._local_string(high, zone)}
        for low, high in windows
    ]


def _display_candidate(
    db, owner, event, row, action, reply, captured_at, profile, limit, *, now, require_fresh=True
):
    from .work_status import _visible_task

    if (
        not calendar_open_times.recognizes(row["content"])
        or profile not in {"butler", "friend", "robotic"}
        or limit not in {1, 2}
    ):
        raise ValueError()
    if not row["created"] <= captured_at <= now or not exact._timestamp(captured_at):
        raise ValueError()
    source = _source(db, owner, row, action, now, require_fresh=require_fresh)
    if not 0 <= captured_at - source["observed"].timestamp() < exact.FRESH_SECONDS:
        raise ValueError()
    task = _visible_task(db, _account(owner, row), action)
    if task is None:
        raise ValueError()
    explicit = calendar_open_times.explicit_id(row["content"])
    if explicit is not None and explicit != action:
        raise ValueError()
    # An implicit status answer is only valid inside that source action's
    # original ordinary focus, even while a newer focus may exist at dispatch.
    orig_event = task["args"]["local_review"]["event_id"]
    if _focus_serial(db, owner, event) != _focus_serial(db, owner, orig_event):
        raise ValueError()
    form_windows = _opening_form(source, captured_at, limit)
    rendered, _ = calendar_open_times.render(
        task["result"],
        task["args"]["arguments"],
        created=task["created"],
        now=captured_at,
        zone_name=row["timezone"],
        profile=profile,
        spoken=True,
        limit=limit,
    )
    if reply is not None and reply != rendered:
        raise ValueError()
    return (
        {
            "version": VERSION,
            "kind": "display",
            "source_action_id": action,
            "availability_digest": source["source_digest"],
            "reply_digest": _reply_digest(rendered),
            "captured_at": captured_at,
            "profile": profile,
            "limit": limit,
            "count": len(form_windows),
        },
        source,
        form_windows,
    )


def _recorded(db, owner, event_id, row, now, *, require_fresh=True):
    record = db.execute(
        "SELECT proof,acknowledged,epoch FROM calendar_offer_conversation_receipts WHERE account_id=? AND event_id=?",
        (owner, event_id),
    ).fetchone()
    if (
        record is None
        or row is None
        or record["epoch"] != row["epoch"]
        or row["state"] not in {"displayed", "played"}
        or row["action_id"] is not None
    ):
        raise ValueError()
    if not row["created"] <= record["acknowledged"] <= now:
        raise ValueError()
    saved = json.loads(record["proof"])
    if type(saved) is not dict or saved.get("version") != VERSION:
        raise ValueError()
    assistant = db.execute(
        "SELECT content,journal_reply FROM messages WHERE account_id=? AND event_id=? AND role='assistant'",
        (owner, event_id),
    ).fetchone()
    from .store import JOURNAL_REFERENCE

    if assistant is None or (
        _reply_digest(assistant["content"]) != saved.get("reply_digest")
        and not (
            saved.get("kind") == "display"
            and assistant["journal_reply"]
            and assistant["content"] == JOURNAL_REFERENCE
        )
    ):
        raise ValueError()
    return saved, record["acknowledged"]


def _validate_recorded_display(db, owner, event_id, row, saved, now, *, require_fresh=True):
    if saved.get("kind") != "display":
        raise ValueError()
    generated, source, windows = _display_candidate(
        db,
        owner,
        event_id,
        row,
        saved["source_action_id"],
        None,
        saved["captured_at"],
        saved["profile"],
        saved["limit"],
        now=now,
        require_fresh=require_fresh,
    )
    if generated != saved:
        raise ValueError()
    return source, windows


def _prior(db, owner, event_id, row, now, *, require_current=True):
    if row["prior_message_id"] is None:
        raise ValueError()
    boundary = min(row["id"] - 1, row["prior_message_id"])
    prior = db.execute(
        "SELECT event_id FROM messages WHERE account_id=? AND role='user' AND id<=? ORDER BY id DESC LIMIT 1",
        (owner, boundary),
    ).fetchone()
    if prior is None:
        raise ValueError()
    prev_id = prior["event_id"]
    prev = _row(db, owner, prev_id)
    assistant = db.execute(
        "SELECT id,created FROM messages WHERE account_id=? AND event_id=? AND role='assistant'",
        (owner, prev_id),
    ).fetchone()
    # No jumping over an unrelated interposed turn, including a new contact
    # question or SMS. ACK must have been recorded before this exact intake.
    if (
        prev is None
        or assistant is None
        or assistant["id"] > boundary
        or assistant["created"] > row["created"]
        or prev["session_id"] != row["session_id"]
        or prev["generation"] >= row["generation"]
        or _focus_serial(db, owner, event_id) != _focus_serial(db, owner, prev_id)
        or db.execute(
            "SELECT 1 FROM messages WHERE account_id=? AND id>? AND id<=? AND event_id!=?",
            (owner, assistant["id"], boundary, prev_id),
        ).fetchone()
    ):
        raise ValueError()
    if require_current:
        from .studio_conversation_focus import same_focus

        if not same_focus(db, owner, event_id, prev_id):
            raise ValueError()
    saved, acknowledged = _recorded(db, owner, prev_id, prev, now)
    if acknowledged > row["created"]:
        raise ValueError()
    return prev_id, prev, saved


def _matches(selection, count):
    return (
        (selection == "both" and count == 2)
        or (selection == "one" and count == 1)
        or (selection == "all" and count >= 1)
    )


def _question_text(name, profile):
    if profile not in {"butler", "robotic", "friend"}:
        raise ValueError()
    return (
        render_event(
            "mail_recipient_address", name + "?", {"communication": {"wording_profile": profile}}, "voice"
        )
        + " I'll use it only for this Calendar offer review."
    )


def _contact(db, owner, name, now, created):
    key, _ = contacts._alias(name)
    row = db.execute(
        "SELECT alias_key,address,revision FROM mail_contacts WHERE account_id=? AND alias_key=? "
        "AND confirmed<=? AND (expires IS NULL OR expires>?)",
        (owner, key, created, now),
    ).fetchone()
    if row is None or _address(row["address"]) is None:
        return None
    matched = contacts._match_name(db, owner, name, now)
    if type(matched) is not dict or matched.get("address") != row["address"]:
        return None
    return dict(row)


def _display_with_prior(db, owner, event_id, row, now, *, require_fresh=True, require_current=True):
    prev_id, prev, saved = _prior(db, owner, event_id, row, now, require_current=require_current)
    if saved["kind"] == "display":
        source, windows = _validate_recorded_display(
            db, owner, prev_id, prev, saved, now, require_fresh=require_fresh
        )
        return prev_id, saved, source, windows, None
    if saved["kind"] != "question":
        raise ValueError()
    original = intent(prev["content"])
    if original is None or original.address:
        raise ValueError()
    display_id, display_row, display_saved = _prior(
        db, owner, prev_id, prev, now, require_current=require_current
    )
    source, windows = _validate_recorded_display(
        db, owner, display_id, display_row, display_saved, now, require_fresh=require_fresh
    )
    expected = {
        "version": VERSION,
        "kind": "question",
        "display_event_id": display_id,
        "display_digest": exact._hash(display_saved),
        "reply_digest": _reply_digest(_question_text(original.recipient, saved["profile"])),
        "selection": original.selection,
        "profile": saved["profile"],
    }
    if expected != saved or not _matches(original.selection, len(windows)):
        raise ValueError()
    return display_id, display_saved, source, windows, prev_id


def answer_lane(db, owner, event_id, now, *, require_fresh=False):
    """At intake (before normal_turn exists), identify the immediate ACKed question."""
    try:
        row = _row(db, owner, event_id, current_normal=False)
        if row is None or not answer_recognizes(row["content"]):
            return False
        # Focus for the current event is assigned later in this same intake.
        # Do not require its unbound serial here. Check prior event current
        # serial, and full historical proof again after normal binding.
        if row["prior_message_id"] is None:
            return False
        prev_id = db.execute(
            "SELECT event_id FROM messages WHERE account_id=? AND role='user' AND id<=? ORDER BY id DESC LIMIT 1",
            (owner, min(row["id"] - 1, row["prior_message_id"])),
        ).fetchone()
        if prev_id is None:
            return False
        prev = _row(db, owner, prev_id[0])
        from .studio_conversation_focus import current_serial

        if (
            prev is None
            or prev["session_id"] != row["session_id"]
            or prev["generation"] >= row["generation"]
            or _focus_serial(db, owner, prev_id[0]) != current_serial(db, owner)
        ):
            return False
        saved, acknowledged = _recorded(db, owner, prev_id[0], prev, now, require_fresh=False)
        assistant = db.execute(
            "SELECT id,created FROM messages WHERE account_id=? AND event_id=? AND role='assistant'",
            (owner, prev_id[0]),
        ).fetchone()
        boundary = min(row["id"] - 1, row["prior_message_id"])
        if (
            saved["kind"] != "question"
            or acknowledged > row["created"]
            or assistant is None
            or assistant["id"] > boundary
            or assistant["created"] > row["created"]
            or db.execute(
                "SELECT 1 FROM messages WHERE account_id=? AND id>? AND id<=? AND event_id!=?",
                (owner, assistant["id"], boundary, prev_id[0]),
            ).fetchone()
        ):
            return False
        if require_fresh:
            display_id, displayed, source, windows, question_id = _display_with_prior(
                db, owner, event_id, row, now, require_fresh=True, require_current=False
            )
            return question_id is not None and all(low.timestamp() > now for low, _ in source["openings"])
        return True
    except exact._ERRORS:
        return False


def _resolve(db, owner, event_id, now, *, require_fresh=True, require_current=True):
    row = _row(db, owner, event_id)
    if row is None or not row["created"] <= now:
        raise ValueError()
    requested = intent(row["content"])
    answer = answer_address(row["content"]) if requested is None else None
    if requested is None and answer is None:
        raise ValueError()
    display_id, displayed, source, windows, question_id = _display_with_prior(
        db,
        owner,
        event_id,
        row,
        now,
        require_fresh=require_fresh,
        require_current=require_current,
    )
    if answer is not None and question_id is None:
        raise ValueError()
    if requested is not None and not _matches(requested.selection, len(windows)):
        raise ValueError()
    if not 0 <= row["created"] - source["observed"].timestamp() < exact.FRESH_SECONDS:
        raise ValueError()
    if require_fresh and any(
        exact._local_instant(w["start"], exact._zone(row["timezone"])).timestamp() <= now for w in windows
    ):
        raise ValueError()
    contact = None
    if requested is not None:
        if requested.address:
            address = requested.recipient
        else:
            contact = _contact(db, owner, requested.recipient, now, row["created"])
            if contact is None:
                # Only one question hop. If a second named answer is still
                # ambiguous, repeat with the literal address, don't chain.
                if question_id is not None:
                    raise ValueError()
                profile = effective_profile(_account(owner, row)["preferences"], "voice")
                text = _question_text(requested.recipient, profile)
                return text, {
                    "version": VERSION,
                    "kind": "question",
                    "display_event_id": display_id,
                    "display_digest": exact._hash(displayed),
                    "reply_digest": _reply_digest(text),
                    "selection": requested.selection,
                    "profile": profile,
                }
            address = contact["address"]
    else:
        address = answer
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
    expiry = min(
        source["expires_at"],
        *(exact._local_instant(w["start"], exact._zone(row["timezone"])).timestamp() for w in windows),
    )
    if require_fresh and now >= expiry:
        raise ValueError()
    metadata = {
        "version": VERSION,
        "account_id": owner,
        "source_event_id": event_id,
        "source_created": row["created"],
        "source_timezone": row["timezone"],
        "source_digest": _reply_digest(row["content"]),
        "availability_action_id": source["source_action_id"],
        "availability_digest": source["source_digest"],
        "payload_digest": digest(exact.OPERATION, args),
        "expires_at": expiry,
        "display_event_id": display_id,
        "display_digest": exact._hash(displayed),
        "question_event_id": question_id,
        "contact": {"alias_key": contact["alias_key"], "revision": contact["revision"]} if contact else None,
    }
    return args, metadata


def capture_reply(db, owner, session_id, event_id, generation, reply, timings, now):
    """Capture host-only final text/status before presentation (not an ACK)."""
    try:
        row = _row(db, owner, event_id)
        if (
            row is None
            or row["session_id"] != session_id
            or row["generation"] != generation
            or row["state"] != "ready"
            or row["action_id"] is not None
        ):
            return None
        status = timings.get("work_status", {})
        if status.get("resolution") == "saved-open-times":
            from .work_status import VERSION as STATUS_VERSION

            if status.get("version") != STATUS_VERSION or status.get("state") != "verified":
                return None
            account = _account(owner, row)
            profile = effective_profile(account["preferences"], "voice")
            limit = (
                1
                if validate_communication(account["preferences"].get("communication", {}))["voice"]["speed"]
                < 0.75
                else 2
            )
            captured_at = exact._timestamp(now) and now
            candidate, source, _ = _display_candidate(
                db, owner, event_id, row, status["task_id"], reply, captured_at, profile, limit, now=now
            )
            if source["observed"].isoformat() != status.get("receipt_retrieved_at"):
                return None
            return candidate
        if timings.get("calendar_offer_question") is not None:
            question, candidate = _resolve(db, owner, event_id, now)
            return (
                candidate
                if type(question) is str
                and reply == question
                and candidate == timings["calendar_offer_question"]
                else None
            )
    except exact._ERRORS:
        return None
    return None


def record_display(db, owner, session_id, event_id, generation, reply, candidate, now):
    """Same transaction as positive full displayed/played state; no partial ACK."""
    try:
        row = _row(db, owner, event_id)
        if (
            row is None
            or row["session_id"] != session_id
            or row["generation"] != generation
            or row["state"] not in {"displayed", "played"}
            or row["action_id"] is not None
            or (row["state"] == "played" and row["heard"] != len(reply))
            or type(candidate) is not dict
            or candidate.get("reply_digest") != _reply_digest(reply)
            or not db.execute(
                "SELECT 1 FROM messages WHERE account_id=? AND event_id=? AND role='assistant'",
                (owner, event_id),
            ).fetchone()
        ):
            return False
        if candidate.get("kind") == "display":
            generated, _, _ = _display_candidate(
                db,
                owner,
                event_id,
                row,
                candidate["source_action_id"],
                reply,
                candidate["captured_at"],
                candidate["profile"],
                candidate["limit"],
                now=now,
            )
        elif candidate.get("kind") == "question":
            question, generated = _resolve(db, owner, event_id, now)
            if question != reply:
                return False
        else:
            return False
        if generated != candidate:
            return False
        return (
            db.execute(
                "INSERT OR IGNORE INTO calendar_offer_conversation_receipts VALUES(?,?,?,?,?)",
                (owner, event_id, row["epoch"], encode(candidate), now),
            ).rowcount
            == 1
        )
    except exact._ERRORS:
        return False


def proof(db, owner, event_id, now, *, require_fresh=True):
    """Reconstruct the exact offer from positive owner messages and ACK evidence."""
    try:
        args, metadata = _resolve(
            db, owner, event_id, now, require_fresh=require_fresh, require_current=False
        )
        if (
            type(args) is not dict
            or metadata.get("version") != VERSION
            or metadata.get("payload_digest") is None
        ):
            raise ValueError()
        return args, metadata
    except exact._ERRORS:
        raise ProviderError("calendar-conversation-offer-proof-invalid") from None


def source_current(db, owner, event_id, name, args, metadata, now, *, require_fresh=True):
    try:
        return (
            name == exact.OPERATION
            and type(metadata) is dict
            and proof(db, owner, event_id, now, require_fresh=require_fresh) == (args, metadata)
        )
    except ProviderError:
        return False


def respond_exact(session, account, text, event_id, current, *, timings=None):
    """Initial natural explicit intent or previously captured address answer."""
    if requires_clarification(text):
        if timings is not None:
            timings.update(
                model_ms=0.0,
                planning_path="exact-owner-calendar-offer-clarification",
                tool_state="not-dispatched",
            )
        return clarification_reply(), None
    direct = recognizes(text)
    if not direct:
        if not answer_recognizes(text) or session is None:
            return None
        with session.store.read_db() as db:
            if not answer_lane(db, session.account_id, event_id, session.store.clock(), require_fresh=False):
                return None
    if not exact.available(session) or not current():
        return (
            "Offering Calendar times by email needs your normal connected Studio session. Nothing was sent.",
            None,
        )
    from .studio_tasks_create import _normal_scope
    from .voice_conversation import _propose_review

    owner, store = session.account_id, session.store
    try:
        with store.read_db() as db:
            scope = session.context_generation(db)
            row = _row(db, owner, event_id)
            if row is None or row["content"] != text or not _normal_scope(session, db, scope):
                raise ValueError()
            args, metadata = _resolve(db, owner, event_id, store.clock())
            if type(args) is str:
                if timings is not None:
                    timings.update(
                        calendar_offer_question=metadata,
                        model_ms=0.0,
                        planning_path="exact-owner-calendar-offer-address-question",
                        tool_state="not-dispatched",
                    )
                return args, None
            if exact.unresolved_same(db, owner, args, metadata["availability_action_id"]):
                return (
                    "That exact Calendar offer already has a review or recorded outcome. Check Activity. Nothing was sent again.",
                    None,
                )
    except exact._ERRORS:
        return _ERROR, None

    def exact_current():
        if not current() or not exact.available(session):
            return False
        with store.read_db() as db:
            return _normal_scope(session, db, scope) and source_current(
                db, owner, event_id, exact.OPERATION, args, metadata, store.clock()
            )

    started = time.monotonic()
    action, route = _propose_review(
        session.pilot,
        account,
        event_id,
        exact.OPERATION,
        args,
        current=exact_current,
        local_review=True,
        calendar_offer=metadata,
    )
    if timings is not None:
        timings.update(
            model_ms=0.0,
            proposal_ms=(time.monotonic() - started) * 1000,
            planning_path="exact-owner-calendar-offer-conversation",
            tool_state="not-dispatched",
        )
    if not action or route != "LOCAL":
        return "The exact Calendar offer review is no longer available. Nothing was sent.", None
    return (
        render_event(
            "review_ready_native",
            "Check the exact recipient and meeting windows below. Nothing has been sent yet.",
            account["preferences"],
            "voice",
        ),
        action,
    )
