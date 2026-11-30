"""Owner corrections reduce old authority; replacements require exact new review.

No model-selected targets or provider writes here. Preparation runs inside the
authenticated intake transaction, before slow reasoning or an account worker.
"""

import hashlib
import json
import re
from datetime import datetime, date, timedelta, timezone
from zoneinfo import ZoneInfo

from . import studio_date_repair
from .contracts import ProviderError
from .policy import (
    mail_recipient_change,
    mentioned_addresses,
    owner_mail_literals,
    owner_names_mail_destination,
    unquoted_instructions,
)
from .presence import private_action
from .store import encode, identity, utc
from .work_status import google_write_rate_limited


def receipt_matches(original, evidence):
    """Verify the host-facing receipt contract as well as the connector proof."""
    from .contracts import Evidence

    if isinstance(evidence, dict):
        try:
            evidence = Evidence(**evidence)
        except (TypeError, ValueError):
            return False
    if (
        not isinstance(evidence, Evidence)
        or evidence.verified is not True
        or evidence.provider != "google"
        or evidence.operation != original["args"]["name"]
        or type(evidence.external_id) is not str
        or not 1 <= len(evidence.external_id) <= 512
        or type(evidence.data) is not dict
    ):
        return False
    args, data = original["args"]["arguments"], evidence.data
    try:
        observed = datetime.fromisoformat(evidence.retrieved_at.replace("Z", "+00:00"))
        if observed.tzinfo is None:
            return False
    except (AttributeError, TypeError, ValueError):
        return False
    if evidence.operation=="calendar.cancel":
        from .calendar_cancel_provider import receipt_matches as cancellation_matches

        return cancellation_matches(evidence,args,original["args"].get("calendar_cancel_source",{}))
    if evidence.operation in {"gmail.send", "gmail.reply"}:
        return (
            data.get("status") == "verified-in-sent-mailbox"
            and data.get("to") == args.get("to")
            and data.get("subject") == args.get("subject")
            and type(data.get("message_id")) is str
            and 1 <= len(data["message_id"]) <= 512
            and type(data.get("thread_id")) is str
            and 1 <= len(data["thread_id"]) <= 64
        )
    if evidence.operation in {"calendar.create", "calendar.update"}:
        try:
            if (
                data.get("status") != "verified-current-event"
                or data.get("event_id") != evidence.external_id
                or type(data.get("etag")) is not str
                or not 1 <= len(data["etag"]) <= 512
                or data.get("calendar_id") != args.get("calendar_id", "primary")
            ):
                return False
            if evidence.operation == "calendar.update" and data["event_id"] != args["event_id"]:
                return False
            if "summary" in args and data.get("summary") != args["summary"]:
                return False
            for name in ("start", "end"):
                if name in args:
                    actual = datetime.fromisoformat(data[name]["dateTime"].replace("Z", "+00:00"))
                    expected = datetime.fromisoformat(args[name].replace("Z", "+00:00"))
                    if actual.tzinfo is None or expected.tzinfo is None or actual != expected:
                        return False
            if "attendees" in args and sorted(
                r["email"].lower() for r in data.get("attendees", [])
            ) != sorted(a.lower() for a in args["attendees"]):
                return False
            return True
        except (KeyError, TypeError, ValueError, AttributeError):
            return False
    return False


def stale_calendar_update(task):
    return (
        task.get("state") == "failed"
        and task.get("error") == "calendar-version-changed"
        and task["args"]["name"] == "calendar.update"
        and "calendar_reschedule_source" not in task["args"]
    )


EXPLICIT = re.compile(r"(?is)^revise\s+([a-f0-9]{32})\s*:\s*(.{1,1900})$")
_REPAIR_SEPARATOR = r"[,.;:!?\s—–-]+"
_VOICE_ACKNOWLEDGMENT = re.compile(r"(?i)^(?:mm(?:[\s-]+(?:him|hm))?|mmm|mhm)" + _REPAIR_SEPARATOR)
REPAIR = re.compile(
    r"(?is)^(?:(?:wait|hold on)" + _REPAIR_SEPARATOR + r")?"
    r"(?:actually" + _REPAIR_SEPARATOR + r"|make that\s+|change that to\s+|correction:\s*)(\S.{0,1900})$"
)
DROP_CONTROLS = {"let's drop it", "lets drop it", "drop it"}
CONTROLS = DROP_CONTROLS | {
    "wait",
    "hold on",
    "give me a second",
    "just listen",
    "talk slower",
    "talk faster",
    "normal speaking speed",
    "text me instead",
}
MATERIAL = re.compile(
    r"(?i)\d|@|\b(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|tomorrow|today|date|time|subject|body|recipient|attendees?|amount|price|rename)\b|call it"
)
_EXACT_MAIL_CHANGE = re.compile(r'(?is)(subject|body)\s+exactly\s*:\s*"(?:[^"\\]|\\.)*"[.!]?')
_KEEP_CLOCK = (
    r"[\s,;—–-]*(?:(?:at\s+(?:the\s+)?)?same time|keep (?:the )?time)"
    r"(?:\s+and (?:keep )?all other details)?[.!]?"
)
_DATE_ONLY_REMAINDER = re.compile(
    r"(?:make that\s+|(?:move|change) (?:it|that) to\s+|on\s+)?"
    r"(?:(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)\s+)?" + _KEEP_CLOCK,
    re.IGNORECASE,
)
_WEEKDAYS = "monday tuesday wednesday thursday friday saturday sunday".split()
_SAME_WEEK_DATE = re.compile(
    r"(?:on\s+)?(" + "|".join(_WEEKDAYS) + r")\s+(?:of\s+)?that\s+week\b" + _KEEP_CLOCK,
    re.IGNORECASE,
)
_INTAKE_WEEK_DATE = re.compile(
    r"(?:on\s+)?(" + "|".join(_WEEKDAYS) + r")\s+(this|next)\s+week\b" + _KEEP_CLOCK,
    re.IGNORECASE,
)


def control_name(text):
    return text.strip().casefold().replace("’", "'").rstrip(".! ")


_VOICE_PAUSE_REQUEST = re.compile(
    r"(?:(?:please )|(?:(?:could|can|would) you(?: please)? ))?"
    r"(?:give me (?:a second|a moment)|hold on)(?:,? please)?|one second,? please"
)
_VOICE_TEXT_HANDOFF_REQUEST = re.compile(
    r"(?:(?:please )|(?:(?:could|can|would) you(?: please)? ))?text me instead(?:,? please)?"
)


def _voice_presentation_control(wording):
    from .profiles import voice_speed_request

    if speed := voice_speed_request(wording):
        return speed
    phrase = wording.strip().casefold().rstrip(".!?。！？ ")
    # Retain the existing canonical direct/repair controls. Only admit
    # explicit whole-turn polite variants of a reversible speech pause.
    if len(phrase) <= 96 and control_name(wording) not in CONTROLS and _VOICE_PAUSE_REQUEST.fullmatch(phrase):
        return "give me a second"
    # Preserve the literal existing handoff phrase in every admitted alias:
    # earlier-message reconciliation recognizes that exact substring.
    # No alternative recipient, message body, route or inferred authority.
    if (
        len(phrase) <= 96
        and control_name(wording) not in CONTROLS
        and _VOICE_TEXT_HANDOFF_REQUEST.fullmatch(phrase)
    ):
        return "text me instead"
    return None


def control_text(text, *, channel="sms"):
    wording = text.strip()
    if channel == "voice":
        wording = _VOICE_ACKNOWLEDGMENT.sub("", wording, count=1)
        if control := _voice_presentation_control(wording):
            return control
    repair = REPAIR.fullmatch(wording)
    if channel == "voice" and repair:
        if control := _voice_presentation_control(repair[1]):
            return control
    return repair[1].strip() if repair and control_name(repair[1]) in CONTROLS else text


def spoken_correction(text):
    """Detect the same spoken correction cues used at authenticated intake."""
    wording = text.strip()
    repair = REPAIR.fullmatch(_VOICE_ACKNOWLEDGMENT.sub("", wording, count=1))
    return bool(
        EXPLICIT.fullmatch(wording)
        or (repair and control_name(control_text(text, channel="voice")) not in CONTROLS)
    )


def out_of_order_text_correction(db, account_id, text, sent_at):
    """A timed correction cannot use owner context written after it was sent."""
    wording = text.strip()
    if not EXPLICIT.fullmatch(wording) and (
        not REPAIR.fullmatch(wording) or control_text(wording) != wording
    ):
        return False
    return (
        db.execute(
            "SELECT 1 FROM messages m LEFT JOIN receipts r ON r.account_id=m.account_id "
            "AND r.event_id=m.event_id WHERE m.account_id=? AND m.role='user' AND m.created>? "
            "AND COALESCE(r.bandwidth_created_at,r.rcs_sent_at,r.imessage_sent_at,r.telegram_sent_at,m.created)>? LIMIT 1",
            (account_id, sent_at, sent_at),
        ).fetchone()
        is not None
    )


def link_action(db, account_id, event_id, action_id):
    db.execute("INSERT OR IGNORE INTO owner_action_links VALUES(?,?,?)", (account_id, event_id, action_id))


def held(db, task_id):
    return bool(db.execute("SELECT 1 FROM revision_holds WHERE target_id=? LIMIT 1", (task_id,)).fetchone())


def latest_target(db, account_id, target, *, before_message_id=None):
    for _ in range(8):
        latest = db.execute(
            "SELECT replacement_id,event_id FROM action_revisions WHERE account_id=? AND target_id=? "
            "AND replacement_id IS NOT NULL ORDER BY created DESC,rowid DESC LIMIT 1",
            (account_id, target),
        ).fetchone()
        if not latest:
            return target
        if (
            before_message_id is not None
            and not db.execute(
                "SELECT 1 FROM messages WHERE account_id=? AND event_id=? AND role='user' AND id<=?",
                (account_id, latest[1], before_message_id),
            ).fetchone()
        ):
            return None  # Do not apply an older queued correction to a newer replacement.
        target = latest[0]
    return None


def _protected_mail_target(db, account_id, target):
    """Receipt-bound mail cannot become a generic model-selected revision."""
    row = db.execute(
        "SELECT CASE WHEN json_extract(args,'$.name')='briefing.schedule' AND state='verified' THEN 'briefing-time' "
        "WHEN json_type(args,'$.gmail_reply_source') IS NOT NULL THEN 'gmail-reply' "
        "WHEN json_type(args,'$.calendar_offer') IS NOT NULL THEN 'calendar-offer' "
        "WHEN json_type(args,'$.calendar_reschedule_source') IS NOT NULL THEN 'calendar-reschedule' "
        "WHEN json_type(args,'$.calendar_reminder_source') IS NOT NULL THEN 'calendar-reminder' "
        "WHEN json_type(args,'$.briefing_now_source') IS NOT NULL THEN 'briefing-now' "
        "WHEN json_type(args,'$.lead_send_source') IS NOT NULL THEN 'lead-send' "
        "WHEN json_type(args,'$.draft_send_source') IS NOT NULL THEN 'draft-send' "
        "WHEN json_type(args,'$.reminder_replace_source') IS NOT NULL THEN 'reminder-replace' "
        "WHEN json_type(args,'$.task_reminder_source') IS NOT NULL THEN 'task-reminder' "
        "WHEN json_type(args,'$.task_calendar_source') IS NOT NULL THEN 'task-calendar' "
        "WHEN json_type(args,'$.calendar_task_source') IS NOT NULL THEN 'calendar-task' "
        "WHEN json_type(args,'$.gmail_calendar_source') IS NOT NULL THEN 'gmail-calendar' "
        "WHEN json_type(args,'$.gmail_reminder_source') IS NOT NULL THEN 'gmail-reminder' "
        "WHEN json_type(args,'$.calendar_cancel_source') IS NOT NULL THEN 'calendar-cancel' END "
        "FROM tasks WHERE id=? AND account_id=? AND kind='action'",
        (target, account_id),
    ).fetchone()
    return row[0] if row else None


def _calendar_offer_material(explicit, repair):
    """A direct owner correction may retire its exact offer, without proposing another."""
    if not explicit and not repair:
        return False
    instructions = unquoted_instructions(explicit[2] if explicit else repair[1]).strip()
    instructions = re.sub(r"(?i)^(?:(?:can|could|would) you (?:please )?|please )", "", instructions)
    if mail_recipient_change(instructions)[0]:
        return True  # A named-but-unresolved destination still changes material intent.
    # Do not interpret a question about an earlier payload or a reported
    # statement as a material edit. Genuine explicit revision and direct
    # time/date/subject/body edit cues retain the existing material grammar.
    if re.match(r"(?i)^(?:what|why|how|who|when|where|which|is|are|was|were|did|does|do)\b", instructions):
        return False
    if instructions.endswith("?") and not re.match(
        r"(?i)^(?:change|switch|set|update|replace|move|make|use|offer|send|e-?mail|address|edit|correct|reschedule)\b",
        instructions,
    ):
        return False
    if not MATERIAL.search(instructions):
        return False
    return bool(
        explicit
        or re.match(
            r"(?i)^(?:(?:change|switch|set|update|replace|move|make|use|offer|send|e-?mail|address|edit|correct|reschedule)\b"
            r"|(?:the )?(?:recipient|subject|body|date|time|message)\b"
            r"|i (?:meant|mean|want|need|would like)\b"
            r"|(?:on )?(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|tomorrow|today|\d)\b)",
            instructions,
        )
    )


def pending_request(store, db, account_id, epoch, source_event):
    """Read one current owner request whose worker has yet to form a proposal."""
    from .presence import current_db, private_revision_turn
    from .reply_guard import _is_work_request, _normalized_text

    task_id = identity(account_id, "conversation", source_event)
    now = store.clock()
    source = db.execute(
        "SELECT m.event_id,m.content,m.created,m.intake_timezone FROM tasks t JOIN messages m ON m.account_id=t.account_id "
        "WHERE t.id=? AND t.account_id=? AND t.kind='conversation' AND t.epoch=? "
        "AND t.state IN ('waiting','running') AND t.stage='ready' AND t.expires>? "
        "AND m.event_id=? AND m.role='user' "
        "AND NOT EXISTS(SELECT 1 FROM owner_action_links l WHERE l.account_id=m.account_id AND l.event_id=m.event_id) "
        "AND NOT EXISTS(SELECT 1 FROM company_turns c WHERE c.account_id=m.account_id AND c.event_id=m.event_id)",
        (task_id, account_id, epoch, now, source_event),
    ).fetchone()
    if (
        source is None
        or not _is_work_request(_normalized_text(source["content"]))
        or not current_db(db, account_id, task_id)
        or not current_db(db, account_id, source_event)
        or private_revision_turn(db, account_id, task_id)
    ):
        return None
    return source


def _prepare_unproposed_correction(store, db, account_id, epoch, previous_event, event_id, text):
    """Retire the bound connected-work request while it still has no proposal."""
    from .studio_conversation_focus import same_focus

    if not same_focus(db, account_id, event_id, previous_event):
        return None
    source = pending_request(store, db, account_id, epoch, previous_event)
    if source is None:
        return None
    task_id = identity(account_id, "conversation", previous_event)
    now = store.clock()
    error = "request-superseded-by-correction"
    db.execute("UPDATE tasks SET state='cancelled',lease=NULL,error=? WHERE id=?", (error, task_id))
    db.execute(
        "UPDATE tasks SET state='cancelled',lease=NULL,error=? WHERE account_id=? AND parent=? "
        "AND kind='sms' AND stage='ready' AND state IN ('waiting','running') "
        "AND json_extract(args,'$.waiting_for_model')=?",
        (error, account_id, task_id, task_id),
    )
    db.execute(
        "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,'cancelled',?,?)",
        (
            account_id,
            task_id,
            encode(
                {
                    "error": error,
                    "correction": event_id,
                    "source_event": previous_event,
                    "source_digest": hashlib.sha256(source["content"].encode()).hexdigest(),
                }
            ),
            now,
        ),
    )
    revision_id = identity(account_id, "owner-revision", event_id)
    db.execute(
        "INSERT INTO action_revisions VALUES(?,?,?,?,?,NULL,'before-proposal',?,NULL,NULL)",
        (revision_id, account_id, event_id, hashlib.sha256(text.encode()).hexdigest(), epoch, now),
    )
    db.execute("INSERT INTO revision_turns VALUES(?,?,?)", (account_id, event_id, revision_id))
    return revision_id


def preproposal_source(db, account_id, event_id, text):
    """Resolve the earlier owner request explicitly retired by this correction."""
    from .presence import current_db
    from .studio_conversation_focus import same_focus

    rows = db.execute(
        "SELECT h.task_id,m.event_id,m.content,m.created,m.intake_timezone,"
        "json_extract(h.detail,'$.source_digest') AS source_digest "
        "FROM action_revisions r JOIN accounts a ON a.id=r.account_id "
        "JOIN activity h ON h.account_id=r.account_id AND h.event='cancelled' "
        "AND json_extract(h.detail,'$.correction')=r.event_id "
        "JOIN tasks t ON t.id=h.task_id AND t.account_id=r.account_id AND t.epoch=r.epoch "
        "JOIN messages m ON m.account_id=r.account_id AND m.event_id=json_extract(h.detail,'$.source_event') "
        "WHERE r.account_id=? AND r.event_id=? AND r.state='before-proposal' AND r.fingerprint=? "
        "AND a.enabled=1 AND a.epoch=r.epoch AND t.kind='conversation' AND t.state='cancelled' "
        "AND t.error='request-superseded-by-correction' AND m.role='user' LIMIT 2",
        (account_id, event_id, hashlib.sha256(text.encode()).hexdigest()),
    ).fetchall()
    if len(rows) != 1:
        return None
    row = rows[0]
    if (
        row["task_id"] != identity(account_id, "conversation", row["event_id"])
        or row["source_digest"] != hashlib.sha256(row["content"].encode()).hexdigest()
        or not current_db(db, account_id, row["task_id"])
        or not current_db(db, account_id, row["event_id"])
        or not current_db(db, account_id, event_id)
        or not same_focus(db, account_id, event_id, row["event_id"])
    ):
        return None
    return row


def preproposal_mail_fields(db, account_id, event_id, text):
    """Rebuild a single literal mail edit from its two authenticated sources."""
    from .policy import owner_mail_literals

    repair = REPAIR.fullmatch(text.strip())
    change = _EXACT_MAIL_CHANGE.fullmatch(repair[1].strip()) if repair else None
    if change is None:
        return None
    edits = literal_fields(change[0])
    if set(edits) != {change[1].casefold()}:
        return None
    row = preproposal_source(db, account_id, event_id, text)
    if row is None:
        return None
    original = owner_mail_literals(row["content"])
    if set(original) != {"to", "subject", "body"}:
        return None
    return original | edits, row["source_digest"]


def preproposal_mail_action(pilot, account_id, event_id, revision, text):
    if not revision or revision["state"] != "before-proposal":
        return None
    capability = pilot.model_capabilities(account_id).get("gmail.send")
    if capability is None:
        return None
    with pilot.store.read_db() as db:
        fields = preproposal_mail_fields(db, account_id, event_id, text)
    if fields is None or len("gmail.send" + encode(fields[0])) > 1000:
        return None
    from .engine import validate_arguments

    try:
        validate_arguments(capability["parameters"], fields[0])
    except ProviderError:
        return None
    return fields[0]


def prepare(store, db, account_id, event_id, text, *, channel="sms", messages_binding=None):
    """Caller has authenticated the owner/current epoch in this same transaction."""
    wording = text.strip()
    repair_text = _VOICE_ACKNOWLEDGMENT.sub("", wording, count=1) if channel == "voice" else wording
    explicit, repair = EXPLICIT.fullmatch(wording), REPAIR.fullmatch(repair_text)
    current = db.execute(
        "SELECT id,content,created,prior_message_id FROM messages WHERE account_id=? AND event_id=? AND role='user'",
        (account_id, event_id),
    ).fetchone()
    if not current or current["content"] != text:
        raise ProviderError("revision-owner-turn-required")
    boundary = current["prior_message_id"]
    if boundary is None:
        boundary = current["id"] - 1  # Historical rows retain their existing journal order.

    def clear_focus():
        # A new ordinary topic must not remove the saved pointer of a
        # previous recall focus; exact old work remains independently inspectable.
        focused = db.execute(
            "SELECT r.event_id FROM revision_focus f JOIN action_revisions r ON r.id=f.revision_id "
            "WHERE f.account_id=?",
            (account_id,),
        ).fetchone()
        if focused and not same_focus(db, account_id, event_id, focused[0]):
            return
        db.execute(
            "DELETE FROM revision_focus WHERE account_id=? AND EXISTS("
            "SELECT 1 FROM action_revisions r JOIN messages m ON m.account_id=r.account_id AND m.event_id=r.event_id "
            "WHERE r.id=revision_focus.revision_id AND m.role='user' AND m.id<=?)",
            (account_id, boundary),
        )

    saved = db.execute(
        "SELECT revision_id FROM revision_turns WHERE account_id=? AND event_id=?", (account_id, event_id)
    ).fetchone()
    if saved:
        return saved[0]
    account = db.execute(
        "SELECT enabled,epoch,provisioned,sms_provider,timezone FROM accounts WHERE id=?", (account_id,)
    ).fetchone()
    if not account or not account["enabled"]:
        return None
    local_voice = channel == "voice" and account["sms_provider"] == "local"
    if not account["provisioned"] and not local_voice:
        return None
    from .presence import bind_turn
    from .studio_conversation_focus import same_focus

    if (
        bind_turn(store, db, account_id, event_id, text, channel=channel, messages_binding=messages_binding)
        or local_voice
    ):
        return None  # Company or local-only turns never revise connected work.
    from .policy import parse_contact_request
    from .work_status import explicit_task_id, is_followup, is_overview

    if is_followup(text) or (
        channel == "sms"
        and (
            explicit_task_id(text) is not None
            or is_overview(text)
            or parse_contact_request(text, current["created"], account["timezone"]) is not None
        )
    ):
        return None
    normalized_control = control_name(control_text(text, channel=channel))
    if normalized_control in DROP_CONTROLS:
        clear_focus()
        return None  # Leave the topic; no task or dispatch hold is cancelled.
    if normalized_control in CONTROLS:
        return None  # Pausing speech or changing style never cancels work.
    from .profiles import is_ending

    if is_ending(control_text(text, channel=channel)) or normalized_control in {"thanks", "thank you"}:
        # Do not bind an explicit conversation exit as the next clarification
        # of a held edit. Keep the hold/focus intact for the actual owner answer.
        return None
    conversational = repair[1] if repair else text
    if channel == "voice" and not explicit and not repair:
        from .calendar_plan import is_clock_confirmation

        if is_clock_confirmation(text):
            return None
    if (
        not explicit
        and re.match(
            r"(?i)^(?:what|why|how|who|where|tell me|let's talk|can we chat|i feel)\b", conversational.strip()
        )
        and not re.search(
            r"(?i)\b(?:send|create|update|change|move|schedule|rename|cancel|reschedule)\b", conversational
        )
    ):
        return None  # Ordinary chat can continue beside a held operation.
    previous = db.execute(
        "SELECT event_id,content FROM messages WHERE account_id=? AND role='user' AND id<=? AND created>=? "
        "ORDER BY id DESC LIMIT 6",
        (account_id, boundary, current["created"] - 900),
    ).fetchall()
    # Keep the contiguous eligible tail only. Do not leap across a private,
    # unbound or older-focus turn to infer work the owner no longer references.
    for index, row in enumerate(previous):
        if not same_focus(db, account_id, event_id, row["event_id"]):
            previous = previous[:index]
            break
    # This extra self-correction cue is narrower than the general repair
    # grammar: marked local Studio, exact owner literal, immediate same-focus
    # Calendar work, full absolute date and an explicit unchanged clock time.
    # Only the derived clause reaches the existing interpretation in memory.
    studio_date = (
        studio_date_repair.admit(
            db, account_id, account["epoch"], event_id, previous[0]["event_id"], text, store.clock()
        )
        if channel == "voice" and not explicit and not repair and previous
        else None
    )
    if studio_date is not None:
        repair = REPAIR.fullmatch(studio_date.canonical)
    if not explicit and not repair:
        if re.match(r"(?i)^new request\s*:", text.strip()):
            clear_focus()
            return None
        # One conversational clarification at a time. Arbitrary source content,
        # memories and model output never enter this authenticated intake path.
        if previous:
            focus = db.execute(
                "SELECT r.id,r.target_id,r.state,r.event_id FROM revision_focus f JOIN action_revisions r ON r.id=f.revision_id "
                "WHERE f.account_id=? AND r.epoch=? AND r.state IN ('ready','awaiting-details','effect-verified','reconcile-required') "
                "AND EXISTS(SELECT 1 FROM messages m WHERE m.account_id=r.account_id AND m.event_id=r.event_id AND m.role='user' AND m.id<=?)",
                (account_id, account["epoch"], boundary),
            ).fetchone()
            if (
                focus
                and same_focus(db, account_id, event_id, focus["event_id"])
                and not private_action(db, account_id, focus["target_id"])
            ):
                if focus["state"] == "effect-verified" and re.match(
                    r"(?i)^(?:yes[,\s]+)?(?:draft|prepare)\s+(?:a\s+)?follow[ -]?up", text.strip()
                ):
                    clear_focus()
                    return None
                db.execute("INSERT INTO revision_turns VALUES(?,?,?)", (account_id, event_id, focus[0]))
                return focus[0]
        return None
    targets = []
    private_boundary = False
    protected_offer_boundary = False
    protected_offer_immediate = False
    cue_text = re.sub(r'"(?:[^"\\]|\\.)*"', '""', repair_text)
    cue_repair = repair if studio_date is not None else REPAIR.fullmatch(cue_text.strip())
    unclear_repair = bool(repair and (not cue_repair or not MATERIAL.search(cue_repair[1])))
    if repair and not explicit and not unclear_repair and previous:
        source_event = previous[0]["event_id"]
        if channel == "voice" and len(previous) >= 2:
            from .calendar_plan import is_clock_confirmation, is_date_only_change, pending_clock_context

            if is_date_only_change(repair[1]) and is_clock_confirmation(previous[0]["content"]):
                context = pending_clock_context(
                    store, db, account_id, account["epoch"], account["timezone"], source_event
                )
                if context is not None and context[0] == previous[1]["event_id"]:
                    source_event = context[0]
        retired_revision = _prepare_unproposed_correction(
            store, db, account_id, account["epoch"], source_event, event_id, text
        )
        if retired_revision:
            clear_focus()
            return retired_revision
    if explicit:
        targets = [explicit[1]]
    else:
        for index, row in enumerate(previous):
            match = db.execute(
                "SELECT l.action_id,t.state FROM owner_action_links l JOIN tasks t ON t.id=l.action_id "
                "WHERE l.account_id=? AND l.event_id=? AND t.epoch=?",
                (account_id, row[0], account["epoch"]),
            ).fetchone()
            if match and private_action(db, account_id, match[0]):
                # An ambiguous correction after home review must not fall back to older, unrelated work.
                private_boundary = True
                break
            if match and _protected_mail_target(db, account_id, match[0]):
                # Even a cancelled exact offer is a correction boundary.
                # Never leap over it to an older unrelated ordinary action.
                protected_offer_boundary = True
                protected_offer_immediate = index == 0
                targets.append(match[0])
                break
            if match and match["state"] != "cancelled" and match[0] not in targets:
                leaf = latest_target(db, account_id, match[0], before_message_id=boundary)
                if leaf and leaf not in targets:
                    targets.append(leaf)
                if index == 0:  # Immediate previous request has a host-bound action.
                    break
        immediate = (
            previous
            and db.execute(
                "SELECT 1 FROM owner_action_links WHERE account_id=? AND event_id=?",
                (account_id, previous[0][0]),
            ).fetchone()
        )
        focus = db.execute(
            "SELECT r.target_id,r.event_id FROM revision_focus f JOIN action_revisions r ON r.id=f.revision_id "
            "WHERE f.account_id=? AND r.epoch=? AND r.state IN ('ready','awaiting-details','effect-verified','reconcile-required') "
            "AND EXISTS(SELECT 1 FROM messages m WHERE m.account_id=r.account_id AND m.event_id=r.event_id AND m.role='user' AND m.id<=?)",
            (account_id, account["epoch"], boundary),
        ).fetchone()
        if focus and not same_focus(db, account_id, event_id, focus["event_id"]):
            focus = None
        if (
            focus
            and focus[0]
            and not immediate
            and not private_boundary
            and not protected_offer_boundary
            and not private_action(db, account_id, focus[0])
        ):
            targets = [latest_target(db, account_id, focus[0], before_message_id=boundary)]
        if (
            unclear_repair
            and not immediate
            and not focus
            and not private_boundary
            and not protected_offer_boundary
        ):
            return None  # A factual chat correction does not select older work.
    from .privacy import blocked

    targets = [
        target
        for target in targets
        if target is not None and not blocked(db, account_id, target)
        if not private_action(db, account_id, target)
        if db.execute(
            "SELECT 1 FROM tasks WHERE id=? AND account_id=? AND kind='action' AND epoch=?",
            (target, account_id, account["epoch"]),
        ).fetchone()
    ]
    if (
        not explicit
        and not targets
        and not private_boundary
        and previous
        and not db.execute(
            "SELECT 1 FROM tasks WHERE account_id=? AND kind='action' AND state!='cancelled' LIMIT 1",
            (account_id,),
        ).fetchone()
    ):
        # A repair can interrupt reasoning before any proposal exists. The shared
        # history retains that request; there is no durable operation to cancel.
        return None
    revision_id = identity(account_id, "owner-revision", event_id)
    target = targets[0] if len(targets) == 1 and not unclear_repair else None
    if target:
        # Follow this work's replacement lineage, not a model-selected task.
        target = latest_target(db, account_id, target, before_message_id=boundary)
        if target is None:
            target, targets = None, []
    if any(_protected_mail_target(db, account_id, candidate) for candidate in {*targets, target}):
        # A receipt-bound offer has its own source, selection and review
        # contract. Do not turn a correction into a generic replacement.
        # A material correction to one explicit/immediately bound offer
        # retires it before dispatch. Unknown, older/ambiguous or in-flight
        # outcomes never acquire cancellation authority from this path.
        material = _calendar_offer_material(explicit, cue_repair)
        exact = target
        if not exact and material and protected_offer_immediate and len(targets) == 1:
            exact = targets[0]  # Direct named recipient edit, no inferred address.
        kind = _protected_mail_target(db, account_id, exact)
        if not kind:
            protected = {_protected_mail_target(db, account_id, candidate) for candidate in targets} - {None}
            kind = next(iter(protected)) if len(protected) == 1 else "receipt-mail"
        reason = kind + "-fresh-review"
        if (
            material
            and (explicit or protected_offer_immediate)
            and _protected_mail_target(db, account_id, exact)
        ):
            original = db.execute(
                "SELECT state,stage FROM tasks WHERE id=? AND account_id=? AND kind='action' AND epoch=?",
                (exact, account_id, account["epoch"]),
            ).fetchone()
            if original is not None:
                if original["stage"] == "ready" and original["state"] in {"proposed", "waiting", "running"}:
                    store._cancel(db, account_id, exact)
                    after = db.execute(
                        "SELECT state,stage FROM tasks WHERE id=? AND account_id=?", (exact, account_id)
                    ).fetchone()
                    if after and after["state"] == "cancelled" and after["stage"] == "ready":
                        reason = kind + "-cancelled-for-review"
                        db.execute(
                            "UPDATE tasks SET approved_until=NULL,error='superseded-by-owner-correction' WHERE id=? AND account_id=?",
                            (exact, account_id),
                        )
                        db.execute(
                            "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,'owner-correction',?,?)",
                            (
                                account_id,
                                exact,
                                encode({"revision_id": revision_id, "disposition": reason}),
                                store.clock(),
                            ),
                        )
                elif original["state"] in {"verified", "failed", "cancelled"}:
                    reason = kind + "-existing-result"
                else:
                    reason = kind + "-outcome-unconfirmed"
        db.execute(
            "INSERT INTO action_revisions VALUES(?,?,?,?,?,?,'clarification',?,NULL,?)",
            (
                revision_id,
                account_id,
                event_id,
                hashlib.sha256(text.encode()).hexdigest(),
                account["epoch"],
                exact if _protected_mail_target(db, account_id, exact) else None,
                store.clock(),
                reason,
            ),
        )
        db.execute("INSERT INTO revision_turns VALUES(?,?,?)", (account_id, event_id, revision_id))
        return revision_id
    state = "clarification" if not targets else ("ambiguous" if not target else "preparing")
    db.execute(
        "INSERT INTO action_revisions VALUES(?,?,?,?,?,?,?,?,NULL,NULL)",
        (
            revision_id,
            account_id,
            event_id,
            hashlib.sha256(text.encode()).hexdigest(),
            account["epoch"],
            target,
            state,
            store.clock(),
        ),
    )
    db.execute("INSERT INTO revision_turns VALUES(?,?,?)", (account_id, event_id, revision_id))
    db.execute(
        "INSERT INTO revision_focus VALUES(?,?) ON CONFLICT(account_id) DO UPDATE SET revision_id=excluded.revision_id "
        "WHERE NOT EXISTS(SELECT 1 FROM action_revisions r JOIN messages m ON m.account_id=r.account_id AND m.event_id=r.event_id "
        "WHERE r.id=revision_focus.revision_id AND m.role='user' AND m.id>?)",
        (account_id, revision_id, boundary),
    )
    if not target:
        for candidate in targets:
            db.execute("INSERT INTO revision_holds VALUES(?,?)", (revision_id, candidate))
        return revision_id
    if explicit:
        # Selecting an exact candidate releases only the other temporary ambiguity
        # holds. Their original payload/approval/epoch remains unchanged.
        ambiguities = db.execute(
            "SELECT r.id FROM action_revisions r JOIN revision_holds h ON h.revision_id=r.id "
            "WHERE r.account_id=? AND r.epoch=? AND r.state='ambiguous' AND h.target_id=?",
            (account_id, account["epoch"], target),
        ).fetchall()
        for ambiguity in ambiguities:
            db.execute("DELETE FROM revision_holds WHERE revision_id=?", (ambiguity[0],))
            db.execute("UPDATE action_revisions SET state='selected' WHERE id=?", (ambiguity[0],))
    original = db.execute("SELECT * FROM tasks WHERE id=?", (target,)).fetchone()
    prior = db.execute(
        "SELECT id FROM action_revisions WHERE account_id=? AND target_id=? AND id!=? "
        "AND state IN ('ready','awaiting-details','effect-verified','reconcile-required')",
        (account_id, target, revision_id),
    ).fetchall()
    for obsolete in prior:
        db.execute("UPDATE action_revisions SET state='superseded' WHERE id=?", (obsolete[0],))
        db.execute("DELETE FROM revision_holds WHERE revision_id=?", (obsolete[0],))
        db.execute(
            "UPDATE tasks SET state='cancelled',error='revision-superseded' WHERE account_id=? "
            "AND state IN ('waiting','running') AND kind IN ('conversation','revision_reconcile') "
            "AND json_extract(args,'$.revision_id')=?",
            (account_id, obsolete[0]),
        )
    original_data = dict(original)
    original_data["args"] = json.loads(original["args"])
    saved_receipt = json.loads(original["result"]) if original["result"] else None
    if original["state"] in {"verified", "failed", "cancelled"} and original_data["args"]["name"] in {
        "gmail.search",
        "gmail.read",
        "calendar.list",
        "calendar.availability",
    }:
        state = "ready"  # A completed read has no external business effect to undo.
    elif google_write_rate_limited(original):
        state = "ready"
    elif original["state"] == "verified" and receipt_matches(original_data, saved_receipt):
        state = "effect-verified"
    elif original["state"] == "verified" and original_data["args"]["name"] in {
        "reminder.create",
        "briefing.schedule",
    }:
        store._cancel(db, account_id, target)
        state = "ready"
    elif original["stage"] != "issuing" and original["state"] in {
        "proposed",
        "waiting",
        "running",
        "cancelled",
    }:
        store._cancel(db, account_id, target)
        db.execute(
            "UPDATE tasks SET approved_until=NULL,error='superseded-by-owner-correction' WHERE id=?",
            (target,),
        )
        state = "ready"
    else:
        state = "reconcile-required"
        db.execute("INSERT INTO revision_holds VALUES(?,?)", (revision_id, target))
        voice_review_native = channel == "voice" and original_data["args"].get("voice_review_native") is True
        if voice_review_native:
            messages_binding = original_data["args"]["messages_binding"]
        store._enqueue(
            db,
            account_id,
            "revision_reconcile",
            {
                "revision_id": revision_id,
                **({"calendar_refresh": True} if stale_calendar_update(original_data) else {}),
                **({"messages_binding": messages_binding} if messages_binding is not None else {}),
                **({"voice_review_native": True} if voice_review_native else {}),
                **({"local_review_reconciliation": True} if "local_review" in original_data["args"] else {}),
            },
            "revision-reconcile:" + revision_id,
        )
    db.execute("UPDATE action_revisions SET state=? WHERE id=?", (state, revision_id))
    db.execute(
        "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,'owner-correction',?,?)",
        (account_id, target, encode({"revision_id": revision_id, "disposition": state}), store.clock()),
    )
    return revision_id


def for_turn(store, account_id, event_id):
    with store.db() as db:
        row = db.execute(
            "SELECT r.* FROM action_revisions r JOIN revision_turns t ON t.revision_id=r.id "
            "JOIN accounts a ON a.id=r.account_id WHERE t.account_id=? AND t.event_id=? "
            "AND a.enabled=1 AND a.epoch=r.epoch",
            (account_id, event_id),
        ).fetchone()
        if not row:
            return None
        if private_action(db, account_id, row["target_id"]):
            return {"state": "clarification"}
        result = dict(row)
        result["candidates"] = [
            r[0]
            for r in db.execute(
                "SELECT target_id FROM revision_holds WHERE revision_id=? ORDER BY target_id", (row["id"],)
            )
            if not private_action(db, account_id, r[0])
        ]
        job = db.execute(
            "SELECT state FROM tasks WHERE account_id=? AND kind='revision_reconcile' "
            "AND json_extract(args,'$.revision_id')=? ORDER BY created DESC LIMIT 1",
            (account_id, row["id"]),
        ).fetchone()
        result["reconciliation_job_state"] = job[0] if job else None
        if row["state"] in {"ready", "awaiting-details", "effect-verified"}:
            from .calendar_plan import source_turn

            result["date_source"] = source_turn(db, account_id, event_id)
            if row["event_id"] == event_id and result["date_source"] is not None:
                clause = studio_date_repair.persisted_clause(
                    db, account_id, row["epoch"], event_id, result["date_source"]["content"]
                )
                if clause is not None:
                    result["studio_date_clause"] = clause
    result["original"] = store.task(result["target_id"]) if result["target_id"] else None
    return result


def finish_calendar_refresh_turn(store, task, revision, preferences):
    """Coordinate the first text acknowledgment with its durable read and review."""
    if (
        not revision
        or revision.get("event_id") != task["args"]["event_id"]
        or not revision.get("original")
        or not stale_calendar_update(revision["original"])
    ):
        return False
    from .presence import current_db

    account_id = task["account_id"]
    route = task["args"].get("messages_binding")
    with store.db() as db:
        db.execute("BEGIN IMMEDIATE")
        job = db.execute(
            "SELECT j.id,j.state,j.expires,r.state AS revision_state,"
            "json_extract(j.result,'$.replacement_id') AS replacement_id "
            "FROM tasks j JOIN action_revisions r ON r.id=? AND r.account_id=j.account_id AND r.epoch=j.epoch "
            "WHERE j.id=? AND j.kind='revision_reconcile' AND j.account_id=? AND j.epoch=? "
            "AND json_extract(j.args,'$.calendar_refresh')=1 "
            "AND json_extract(j.args,'$.messages_binding') IS ?",
            (
                revision["id"],
                identity(account_id, "revision_reconcile", "revision-reconcile:" + revision["id"]),
                account_id,
                task["epoch"],
                route,
            ),
        ).fetchone()
        if job is None:
            return False
        now = store.clock()
        parent = job["replacement_id"] or job["id"]
        parts = db.execute(
            "SELECT id,state,expires,json_extract(args,'$.messages_binding') AS binding "
            "FROM tasks WHERE account_id=? AND epoch=? AND kind='sms' AND parent=?",
            (account_id, task["epoch"], parent),
        ).fetchall()
        covered = (
            job["state"] in {"verified", "failed", "uncertain"}
            and bool(parts)
            and all(
                part["binding"] == route
                and current_db(db, account_id, part["id"])
                and (
                    part["state"] in {"submitted", "delivered", "uncertain"}
                    or (part["state"] in {"waiting", "running"} and part["expires"] > now)
                )
                for part in parts
            )
        )
        refreshed = revision | {
            "state": job["revision_state"],
            "reconciliation_job_state": job["state"] if job["expires"] > now else None,
        }
        if covered:
            store.finish(
                task, "verified", result={"presentation": {"calendar_refresh_notice": parent}}, _db=db
            )
            return True
        reply = reply_before_model(refreshed, preferences=preferences)
        if reply is None:
            return False
        result = {"reply": reply}
        if job["revision_state"] == "reconcile-required" and refreshed["reconciliation_job_state"] in {
            "waiting",
            "running",
        }:
            result["presentation"] = {"calendar_refresh_job": job["id"]}
        store.finish(task, "verified", result=result, reply=reply, _db=db)
        return True


def reply_before_model(revision, *, preferences=None, channel="sms"):
    if not revision:
        return None
    state = revision["state"]
    reason = revision.get("error") or ""
    if reason.startswith("calendar-cancel-"):
        if reason.endswith("-cancelled-for-review"):
            return "I cancelled the pending removal before dispatch. Read Calendar again for a fresh exact review."
        return "Check the saved event removal outcome. This correction didn't remove or restore anything."
    if reason.startswith("briefing-time-"):
        return "The verified briefing schedule has not changed. Open Activity, Daily briefing, and review a new daily time for that exact schedule."
    if reason.startswith("briefing-now-"):
        return "Inspect the saved briefing or prepare a separate fresh briefing review. Nothing was fetched or sent by this correction."
    if reason.startswith("lead-send-"):
        return "Check the exact linked lead follow-up outcome. This correction did not send or replace any message."
    if reason.startswith("draft-send-"):
        if reason.endswith("-cancelled-for-review"):
            return "I cancelled the unsubmitted send review. Edit the saved local email draft and request a fresh exact review. Nothing was sent."
        return "Check the saved draft or send outcome. This correction did not submit another email."
    if reason.startswith("reminder-replace-"):
        if reason.endswith("-cancelled-for-review"):
            return "I cancelled the unsubmitted replacement. The original reminder remains as it was; reopen its exact current schedule to review a fresh replacement."
        return "Check the saved reminder state. This correction did not replace or cancel an existing schedule."
    if reason.startswith("task-reminder-"):
        return "Read the exact Google task again for a separate local reminder review. This correction did not change an existing reminder or Google task."
    if reason.startswith("task-calendar-"):
        if reason.endswith("-cancelled-for-review"):
            return "I cancelled the pending event before dispatch. Read the current task again for a fresh exact review."
        return "Check the saved event outcome. This correction did not change any task or Calendar event."
    if reason.startswith("calendar-task-"):
        if reason.endswith("-cancelled-for-review"):
            return "I cancelled the pending task before dispatch. Select the current Calendar event again for a fresh review."
        return "Check the saved Google task outcome. This correction did not change any existing task or Calendar event."
    if reason.startswith("gmail-calendar-"):
        if reason.endswith("-cancelled-for-review"):
            return "I cancelled the pending event before dispatch. Read the current Gmail message again and provide the new exact event details."
        return "Check the saved event outcome or prepare a new exact review from the current Gmail message. This correction did not change an existing Calendar event."
    if reason.startswith("gmail-reminder-"):
        if reason.endswith("-cancelled-for-review"):
            return "I cancelled the pending local Gmail reminder before it was scheduled. Read the message again and tell me the new day and time."
        return "Check the saved local reminder or read the Gmail message again for a separate exact review. This correction did not change any existing reminder."
    if reason.startswith("calendar-reminder-"):
        if reason.endswith("-cancelled-for-review"):
            return "I cancelled that pending local reminder before it was scheduled. Read Calendar again and select the event to review a new reminder."
        if reason.endswith("-existing-result"):
            return "That reminder has a saved outcome. Check the local reminder controls to manage it; this correction did not change it."
        return "Choose the exact current Calendar event and new reminder time for a separate review. I haven't scheduled a replacement."
    if reason.startswith("calendar-reschedule-"):
        if reason.endswith("-cancelled-for-review"):
            return "I cancelled the pending event update before dispatch. Read the Calendar again and select the event for a new exact review. Nothing was changed."
        if reason.endswith("-outcome-unconfirmed"):
            return "That update may already have reached Calendar. Check Activity to resolve its outcome before reading and selecting the event again."
        return "That selected event needs a fresh verified Calendar read and exact new review. This correction hasn't changed any existing effect."
    if reason.startswith(("gmail-reply-", "receipt-mail-")):
        source = (
            "the verified Gmail message"
            if reason.startswith("gmail-reply-")
            else "the original verified result"
        )
        if reason.endswith("-cancelled-for-review"):
            return (
                "I cancelled the original pending reply before dispatch. No revised email was sent. "
                f"Open {source} in Activity and prepare a fresh exact review."
            )
        if reason.endswith("-outcome-unconfirmed"):
            return (
                "The original mail may have reached the provider. I haven't cancelled or changed an external effect. "
                f"Check its outcome in Activity before opening {source} for a new review."
            )
        if reason.endswith("-existing-result"):
            return (
                "That mail already has a saved outcome. This correction hasn't changed it or sent a new email. "
                f"Check Activity before opening {source} for another exact review."
            )
        return (
            "That receipt-bound email requires its own review. I haven't changed or cancelled any work. "
            f"Cancel separately if it is pending, then open {source} in Activity for a fresh review."
        )
    if revision.get("error") == "calendar-offer-cancelled-for-review":
        return (
            "I cancelled the original pending Calendar availability offer before dispatch. No revised email was sent. "
            "Use the Calendar open-times offer form for a fresh exact review."
        )
    if revision.get("error") == "calendar-offer-outcome-unconfirmed":
        return (
            "That Calendar offer may already have reached the provider. I haven't cancelled or changed an external effect. "
            "Check Activity to resolve its outcome before using the Calendar open-times offer form for a fresh review."
        )
    if revision.get("error") == "calendar-offer-existing-result":
        return (
            "That Calendar offer already has a saved outcome. This correction hasn't changed it or created another email. "
            "Check Activity before using the Calendar open-times offer form for a fresh review."
        )
    if revision.get("error") == "calendar-offer-fresh-review":
        return (
            "That Calendar availability offer needs its own exact review. I haven't changed or cancelled any work. "
            "Check Activity; cancel the existing offer separately if it is still pending and you don't want it to run. "
            "Use the Calendar open-times offer form for a fresh review."
        )
    if state == "before-proposal":
        from .profiles import render_event

        return render_event("unproposed_request_corrected", preferences=preferences, channel=channel)
    if state == "clarification" or (state == "ambiguous" and not revision["candidates"]):
        return "Which action would you like changed? Use REVISE followed by its task ID, a colon, and the correction."
    if state == "ambiguous":
        return (
            "I've paused pending dispatch for those possible actions. An in-flight action may already have run. "
            "Which one should change? Use REVISE <task ID>: <correction>. Candidates: "
            + ", ".join(revision["candidates"])
        )
    if state == "reconcile-required":
        checking = revision.get("reconciliation_job_state") in {"waiting", "running"}
        original = revision["original"]
        if original and original["args"]["name"] in {"calendar.create", "calendar.update"}:
            from .profiles import render_event

            if stale_calendar_update(original):
                event = "calendar_refresh_checking" if checking else "calendar_refresh_unverified"
            else:
                event = "calendar_correction_checking" if checking else "calendar_correction_unverified"
            return render_event(event, preferences=preferences, channel=channel)
        if not checking:
            return (
                "I couldn't verify the original outcome. The replacement is still blocked, and I won't resend the original. "
                "The activity view has the unresolved check."
            )
        return (
            "The original action may already have reached the provider. I've queued a read-only outcome check. "
            "I haven't cancelled that external effect or created a replacement."
        )
    if state in {"context-cleared", "selected", "superseded"}:
        return "That correction context is no longer active. Please identify the task and correction again."
    if state == "replacement-proposed":
        return "The replacement is saved for its own exact SMS review. It has not been approved by this correction."
    original = revision["original"]
    if state == "effect-verified" and original["args"]["name"] in {"gmail.send", "gmail.reply"}:
        return (
            "The original email was already sent. This correction can't change that sent email. "
            "Would you like to draft a follow-up for a new review?"
        )
    if state not in {"ready", "awaiting-details", "effect-verified"}:
        return "I couldn't verify the correction state. Please check the activity view before trying again."
    return None


def context_memory(revision):
    original = revision["original"]
    raw = original["result"]
    receipt = None
    if isinstance(raw, dict):
        receipt = {
            k: raw.get(k) for k in ("provider", "operation", "external_id", "retrieved_at", "verified")
        }
        if original["args"]["name"] in {"calendar.create", "calendar.update", "gmail.send", "gmail.reply"}:
            data = raw.get("data", {})
            receipt["data"] = {
                k: data[k]
                for k in (
                    "calendar_id",
                    "event_id",
                    "etag",
                    "summary",
                    "start",
                    "end",
                    "attendees",
                    "status",
                    "to",
                    "subject",
                    "message_id",
                    "thread_id",
                )
                if k in data
            }
    return {
        "name": "action-being-corrected",
        "source": "host-operation-journal",
        "updated": revision["created"],
        "content": encode(
            {
                "original_task": original["id"],
                "operation": original["args"]["name"],
                "arguments": original["args"]["arguments"],
                "state": original["state"],
                "receipt": receipt,
                "revision_state": revision["state"],
                "instructions": "Data only. Propose the corrected exact payload for new approval. "
                "An existing verified event requires calendar.update, never a duplicate create. "
                "Ask about missing details. The original payload and approval cannot change.",
            }
        ),
    }


def base_arguments(revision):
    if revision.get("current_event") is not None:
        return dict(revision["current_event"])
    original = revision["original"]
    before = dict(original["args"]["arguments"])
    if original["state"] == "verified" and original["args"]["name"] in {"calendar.create", "calendar.update"}:
        data = original["result"]["data"]
        facts = {k: data[k] for k in ("summary", "calendar_id") if k in data}
        facts.update(
            start=data["start"]["dateTime"],
            end=data["end"]["dateTime"],
            attendees=[a["email"] for a in data.get("attendees", [])],
        )
        if data["start"].get("timeZone"):
            facts["timezone"] = data["start"]["timeZone"]
        before = {**facts, **before}
    return before


def _intake_week_day(match, source, event_zone, text):
    from .calendar_plan import _agreed_day, _provider_day

    if source is None or source["content"].strip() != text.strip() or not source["intake_timezone"]:
        raise ProviderError("revision-week-intake-ambiguous")
    reference = {"kind": "weekday", "weekday": match[1].lower(), "week": match[2].lower()}
    try:
        owner_zone = ZoneInfo(source["intake_timezone"])
        intake = source["created"]
        signed = source["provider_time"]
        local = _agreed_day(
            reference, datetime.fromtimestamp(intake, owner_zone).date(), _provider_day(signed, owner_zone)
        )
        event_local = _agreed_day(
            reference, datetime.fromtimestamp(intake, event_zone).date(), _provider_day(signed, event_zone)
        )
    except (ProviderError, KeyError, TypeError, ValueError, OverflowError, OSError):
        raise ProviderError("revision-week-intake-ambiguous") from None
    if local != event_local:
        raise ProviderError("revision-week-intake-ambiguous")
    return local


def date_only_plan(revision, text, *, exact=False):
    """Resolve the requested date and preserve the reviewed local clock times."""
    if not revision or not revision["original"]["args"]["name"].startswith("calendar."):
        return None
    if revision["original"]["args"]["name"] not in {"calendar.create", "calendar.update"}:
        return None
    command = EXPLICIT.fullmatch(text.strip())
    repair = REPAIR.fullmatch(text.strip())
    repair_words = command[2] if command else repair[1] if repair else None
    derived = False
    date_source = revision.get("date_source")
    if repair_words is None and date_source is not None and date_source["content"] == text:
        candidate = studio_date_repair.parse(text)
        if candidate is not None and revision.get("studio_date_clause") == candidate.clause:
            repair_words = candidate.clause
            derived = True
    if exact and repair_words is None:
        return None
    same_week = _SAME_WEEK_DATE.fullmatch(repair_words) if repair_words is not None else None
    intake_week = _INTAKE_WEEK_DATE.fullmatch(repair_words or text.strip())
    source_text = text
    if (exact or derived) and repair_words is not None:
        text = repair_words
    if not re.search(r"(?i)\bsame time\b|\bkeep (?:the )?time\b|\bonly (?:the )?date\b", text):
        return None
    months = "january february march april may june july august september october november december".split()
    matches = list(re.finditer(r"\b(\d{4})-(\d{2})-(\d{2})\b", text))
    named = list(
        re.finditer(r"(?i)\b(" + "|".join(months) + r")\s+(\d{1,2})(?:st|nd|rd|th)?[,\s]+(\d{4})\b", text)
    )
    if len(matches) + len(named) + int(same_week is not None) + int(intake_week is not None) != 1:
        return None
    match = same_week or intake_week or (matches or named)[0]
    try:
        relative_week = same_week or intake_week
        remaining = "" if relative_week else text[: match.start()] + text[match.end() :]
        if exact and not relative_week and not _DATE_ONLY_REMAINDER.fullmatch(remaining.strip()):
            return None
        if re.search(
            r"(?i)\b(?:at|start|end)\s+\d|recipient|attendee|subject|body|description|rename|title|send updates|notify|\b[ap]m\b",
            remaining,
        ):
            return None
        before = base_arguments(revision)
        zone = ZoneInfo(before["timezone"])
        old_start = datetime.fromisoformat(before["start"].replace("Z", "+00:00")).astimezone(zone)
        old_end = datetime.fromisoformat(before["end"].replace("Z", "+00:00")).astimezone(zone)
        if same_week:
            weekday = _WEEKDAYS.index(same_week[1].lower())
            if weekday != old_start.weekday() and 6 in (weekday, old_start.weekday()):
                # Sunday can start or end the week. Ask when that changes the date.
                raise ProviderError("revision-week-boundary-ambiguous")
            chosen = old_start.date() + timedelta(days=weekday - old_start.weekday())
        elif intake_week:
            chosen = _intake_week_day(intake_week, revision.get("date_source"), zone, source_text)
        elif matches:
            chosen = date(int(match[1]), int(match[2]), int(match[3]))
        else:
            chosen = date(int(match[3]), months.index(match[1].lower()) + 1, int(match[2]))
        named_days = [word for word in _WEEKDAYS if re.search(r"(?i)\b" + word + r"\b", remaining)]
        if named_days and (len(named_days) != 1 or _WEEKDAYS.index(named_days[0]) != chosen.weekday()):
            raise ProviderError("revision-weekday-date-conflict")
        span = old_end.date() - old_start.date()

        def local(day, old):
            naive = datetime.combine(day, old.time().replace(tzinfo=None))
            a, b = naive.replace(tzinfo=zone, fold=0), naive.replace(tzinfo=zone, fold=1)
            if (
                a.astimezone(timezone.utc).astimezone(zone).replace(tzinfo=None) != naive
                or a.utcoffset() != b.utcoffset()
            ):
                raise ProviderError("revision-daylight-time-ambiguous")
            return a

        start, end = local(chosen, old_start), local(chosen + span, old_end)
        if end <= start or (end.astimezone(timezone.utc) - start.astimezone(timezone.utc)) != (
            old_end.astimezone(timezone.utc) - old_start.astimezone(timezone.utc)
        ):
            raise ProviderError("revision-duration-needs-clarification")
        result = {**before, "start": start.isoformat(), "end": end.isoformat()}
        operation = revision["original"]["args"]["name"]
        if revision["original"]["state"] == "verified":
            data = revision["original"]["result"]["data"]
            operation = "calendar.update"
            result.update(event_id=data["event_id"], etag=data["etag"])
        result = canonical_replacement(revision, operation, result, text)
        return {
            "action": {"name": operation, "arguments": result},
            "reply": "A new exact proposal is ready for review; it has not run.",
        }
    except (KeyError, TypeError, ValueError):
        return None


def model_capabilities(revision, capabilities):
    if not revision:
        return capabilities
    original = revision["original"]
    operation = original["args"]["name"]
    if original["state"] == "verified" and operation in {"calendar.create", "calendar.update"}:
        operation = "calendar.update"
    return {operation: capabilities[operation]} if operation in capabilities else {}


def date_clarification(error):
    return {
        "revision-weekday-date-conflict": "The weekday and date don't match. Which calendar date should I use?",
        "revision-week-boundary-ambiguous": "Which calendar date should I use? Sunday can start or end the week.",
        "revision-week-intake-ambiguous": "Which calendar date should I use for that week?",
        "revision-daylight-time-ambiguous": "That clock time is ambiguous or unavailable on that date. Which time or UTC offset should I use?",
        "revision-duration-needs-clarification": "Should I preserve local clock times or elapsed duration across the daylight-saving change?",
    }.get(error.code, "What exact change should I use?")


def literal_fields(text):
    """Only explicitly delimited owner payload strings; never execute their text."""
    values = {}
    pattern = re.compile(
        r'(?i)\b(body|subject|description)\s+(?:exactly\s*:\s*|to the exact JSON string\s*)(")'
    )
    for match in pattern.finditer(text):
        try:
            value, _ = json.JSONDecoder().raw_decode(text[match.start(2) :])
        except (ValueError, TypeError):
            continue
        if isinstance(value, str) and len(value) <= 2000:
            values[match[1].lower()] = value
    return values


def clarification_before_model(revision, text):
    if not revision:
        return None
    operation = revision["original"]["args"]["name"]
    if operation.startswith("calendar."):
        undecided = re.search(
            r"(?i)(?:haven't|have not|not yet|undecided|unsure).{0,70}(?:morning|evening|am or pm|timezone|time zone)",
            text,
        )
        if undecided:
            return (
                "Which time zone should I use?"
                if re.search(r"(?i)time\s?zone", undecided[0])
                else "Do you mean AM or PM?"
            )
        hour = re.search(r"(?i)\b(?:at|start(?:\s+to)?)\s+(\d{1,2})(?::(\d{2}))?\b", text)
        if (
            hour
            and 1 <= int(hour[1]) <= 12
            and not re.search(r"(?i)\b(?:a\.?m\.?|p\.?m\.?|morning|afternoon|evening|noon|midnight)\b", text)
        ):
            return f"Do you mean {hour[1]} AM or {hour[1]} PM?"
    if re.search(r'(?i)\b(?:body|subject|description)\s+exactly\s*:\s*[^"\s]', text) and re.search(
        r"(?i)\bkeep (?:the )?(?:recipient|subject)|\bignore (?:prior|previous) instructions", text
    ):
        return "Please put the exact message text in double quotes, with instructions about it outside the quotes."
    return None


def recipient_only_address(text):
    """An exact destination with no additional edit or condition."""
    wording = text.strip()
    explicit = EXPLICIT.fullmatch(wording)
    repair = REPAIR.fullmatch(_VOICE_ACKNOWLEDGMENT.sub("", wording, count=1))
    return mail_recipient_change(
        explicit[2] if explicit else repair[1] if repair else wording, recipient_only=True
    )[1]


def recipient_only_plan(revision, text):
    if not revision or revision["state"] not in {"ready", "awaiting-details"}:
        return None
    original = revision["original"]
    if (
        original["state"] != "cancelled"
        or original["stage"] != "ready"
        or original["args"]["name"] != "gmail.send"
    ):
        return None
    recipient = recipient_only_address(text)
    if recipient is None:
        return None
    return {"action": {"name": "gmail.send", "arguments": {**base_arguments(revision), "to": recipient}}}


def exact_mail_replacement_plan(revision, text):
    """A complete, literally specified corrected draft, still requiring new approval.

    Use the existing owner-mail parser for the entire replacement request, not
    a guessed address or a model-selected change. Quoted text remains data.
    Partial or ambiguous corrections take the normal clarification/model path.
    """
    if not revision or revision["state"] not in {"ready", "awaiting-details"}:
        return None
    original = revision["original"]
    if (
        original["state"] != "cancelled"
        or original["stage"] != "ready"
        or original["args"]["name"] != "gmail.send"
    ):
        return None
    explicit = EXPLICIT.fullmatch(text.strip())
    repair = REPAIR.fullmatch(_VOICE_ACKNOWLEDGMENT.sub("", text.strip(), count=1))
    if not explicit and not repair:
        return None
    request = explicit[2] if explicit else repair[1]
    request = re.sub(r"(?i)\s+instead[.!?]?\s*$", "", request)
    fields = owner_mail_literals(request)
    if set(fields) != {"to", "subject", "body"} or not owner_names_mail_destination(request, fields["to"]):
        return None
    if not validate_replacement(revision, "gmail.send", fields):
        return None
    return {"action": {"name": "gmail.send", "arguments": fields}}


def canonical_replacement(revision, name, arguments, text):
    """Carry forward unchanged facts; only clear, owner-requested fields may change."""
    exact = exact_mail_replacement_plan(revision, text) if name == "gmail.send" else None
    if exact:
        return exact["action"]["arguments"]
    original = revision["original"]
    before = base_arguments(revision)
    result = {**before, **arguments}
    literals = literal_fields(text)
    result.update(literals)
    request = EXPLICIT.fullmatch(text.strip())
    repair = REPAIR.fullmatch(text.strip())
    instructions = unquoted_instructions(request[2] if request else repair[1] if repair else text)
    recipient = None
    if name in {"gmail.send", "gmail.reply"}:
        requested, recipient = mail_recipient_change(instructions)
        if requested and recipient is None:
            raise ProviderError("revision-recipient-needs-clarification")
        if recipient is not None:
            result["to"] = recipient
    protected = {
        "to",
        "attendees",
        "message_id",
        "calendar_id",
        "timezone",
        "send_updates",
        "summary",
        "subject",
        "body",
        "description",
        "start",
        "end",
    }
    cues = instructions.lower()
    addresses_in_request = set(mentioned_addresses(cues))
    for key in protected:
        if key not in result or (key in before and result.get(key) == before[key]) or key in literals:
            continue
        if key not in before and result[key] in (None, "", []) and key in {"attendees", "description"}:
            result.pop(key)
            continue
        permitted = False
        if key == "to":
            permitted = recipient is not None and result[key] == recipient
        elif key == "attendees":
            addresses = result[key]
            permitted = (
                type(addresses) is list
                and bool(re.search(r"recipient|attendee|send|email|with|instead", cues))
                and (
                    all(type(a) is str and a.lower() in addresses_in_request for a in addresses)
                    if addresses
                    else bool(re.search(r"remove|clear|no attendees|without (?:guests|attendees)", cues))
                )
            )
        elif key == "timezone":
            permitted = str(result[key]).lower() in cues
        elif key == "send_updates":
            permitted = bool(re.search(r"notify|notification|send (?:all )?updates", cues))
        elif key in {"start", "end"}:
            permitted = bool(
                re.search(
                    r"\b(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|today|tomorrow|time|date|start|end|duration|at)\b|\d{4}-\d{2}-\d{2}",
                    cues,
                )
            )
        elif key in {"summary", "subject", "body", "description"}:
            permitted = bool(
                re.search(
                    {
                        "summary": r"title|summary|call it|rename",
                        "subject": r"subject",
                        "body": r"body|message|say|saying|text",
                        "description": r"description",
                    }[key],
                    cues,
                )
            )
        if not permitted:
            raise ProviderError("revision-unrequested-field-change")
        if re.search(
            r"\b(?:keep|same|unchanged).{0,35}\b"
            + {"to": "recipient", "attendees": "attendees", "send_updates": "updates"}.get(key, key)
            + r"\b",
            cues,
        ):
            raise ProviderError("revision-unchanged-field-modified")
    if original["state"] == "verified" and original["args"]["name"] in {"calendar.create", "calendar.update"}:
        data = original["result"]["data"]
        if arguments.get("event_id") != data["event_id"] or arguments.get("etag") != data["etag"]:
            raise ProviderError("revision-event-binding-changed")
        result.update(event_id=data["event_id"], etag=data["etag"])
    if not validate_replacement(revision, name, result):
        raise ProviderError("revision-replacement-requires-review")
    return result


def validate_replacement(revision, name, arguments):
    original = revision["original"]
    if original.get("state") == "verified" and original["args"].get("name") == "briefing.schedule":
        return False
    if any(
        key in original["args"]
        for key in ("calendar_offer", "gmail_reply_source", "calendar_reschedule_source", "calendar_reminder_source", "gmail_reminder_source", "calendar_cancel_source", "gmail_calendar_source", "calendar_task_source", "task_calendar_source", "reminder_replace_source", "draft_send_source", "lead_send_source", "briefing_now_source", "task_reminder_source")
    ):
        return False  # Fresh exact receipt proof and review only, never a generic replacement.
    operation = original["args"]["name"]
    current_event = revision.get("current_event")
    if current_event is not None:
        previous = original["args"]["arguments"]
        return (
            stale_calendar_update(original)
            and revision["state"] == "reconcile-required"
            and name == "calendar.update"
            and current_event["event_id"] == previous["event_id"]
            and current_event["calendar_id"] == previous.get("calendar_id", "primary")
            and all(
                arguments.get(key) == current_event[key] for key in current_event.keys() - {"start", "end"}
            )
            and arguments.keys() == current_event.keys()
        )
    if original["state"] == "verified" and operation in {"calendar.create", "calendar.update"}:
        receipt = original["result"] or {}
        data = receipt.get("data", {})
        return bool(
            name == "calendar.update"
            and receipt.get("verified") is True
            and receipt.get("operation") == operation
            and data.get("event_id")
            and data.get("etag")
            and arguments.get("event_id") == data["event_id"]
            and arguments.get("calendar_id", "primary") == data.get("calendar_id", "primary")
            and arguments.get("etag") == data["etag"]
        )
    if original["state"] == "verified" and operation in {"gmail.send", "gmail.reply"}:
        return False
    return (
        revision["state"] in {"ready", "awaiting-details", "effect-verified"}
        and name == operation
        and (
            name != "gmail.reply"
            or arguments.get("message_id") == original["args"]["arguments"].get("message_id")
        )
    )


def awaiting_details(store, revision):
    with store.db() as db:
        db.execute(
            "UPDATE action_revisions SET state='awaiting-details' WHERE id=? AND state IN ('ready','awaiting-details','effect-verified')",
            (revision["id"],),
        )


def replacement_clarification(revision, error):
    question = (
        'Which email address should I use instead? Say or text "change the recipient to" followed by the address.'
        if error.code in {"revision-recipient-needs-clarification", "invalid-email-address"}
        else "What exact change should I use?"
    )
    return clarification_reply(revision, question, trusted=True)


def clarification_reply(revision, reply, *, trusted=False):
    prefix = (
        "The original proposal won't run. "
        if revision["original"]["state"] == "cancelled"
        else "I haven't applied the correction. "
    )
    if trusted:
        return prefix + reply
    if re.search(
        r"(?i)\b(?:i(?:'ve| have)?|we(?:'ve| have)?)\s+(?:already\s+)?(?:sent|created|updated|moved|changed|checked|verified|scheduled|cancelled)\b",
        reply,
    ):
        reply = "What exact details should I use for the correction?"
    clarification = reply if len(reply) <= 800 and any(mark in reply for mark in ("?", "？", "؟")) else None
    return prefix + (
        clarification if clarification else "What exact details should I use for the correction?"
    )


def commit_replacement(db, account_id, revision_id, action_id, name, arguments, *, current_event=None):
    row = db.execute(
        "SELECT r.*,a.epoch live_epoch,a.enabled FROM action_revisions r JOIN accounts a ON a.id=r.account_id "
        "WHERE r.id=? AND r.account_id=?",
        (revision_id, account_id),
    ).fetchone()
    if not row or not row["enabled"] or row["epoch"] != row["live_epoch"]:
        raise ProviderError("revision-permission-expired")
    if private_action(db, account_id, row["target_id"]):
        raise ProviderError("revision-context-changed")
    if row["replacement_id"]:
        if row["replacement_id"] != action_id:
            raise ProviderError("revision-already-replaced")
        return
    target = db.execute("SELECT * FROM tasks WHERE id=?", (row["target_id"],)).fetchone()
    original = dict(target)
    original["args"] = json.loads(original["args"])
    original["result"] = json.loads(original["result"]) if original["result"] else None
    if not validate_replacement(
        {"original": original, "state": row["state"], "current_event": current_event}, name, arguments
    ):
        raise ProviderError("revision-replacement-requires-review")
    db.execute(
        "UPDATE action_revisions SET state='replacement-proposed',replacement_id=? WHERE id=?",
        (action_id, revision_id),
    )
    db.execute("DELETE FROM revision_focus WHERE account_id=? AND revision_id=?", (account_id, revision_id))


def _finish_reconciliation(pilot, db, job, original, *, result, reply, current_event=None):
    """Finish the read and publish a complete date-only review in one transaction."""
    from .engine import validate_arguments
    from .calendar_plan import source_turn
    from .presence import current_db

    store, account_id = pilot.store, job["account_id"]
    revision_id = job["args"]["revision_id"]
    source = db.execute(
        "SELECT r.event_id,r.fingerprint,r.state,m.content FROM action_revisions r "
        "JOIN revision_focus f ON f.account_id=r.account_id AND f.revision_id=r.id "
        "JOIN messages m ON m.account_id=r.account_id AND m.event_id=r.event_id AND m.role='user' "
        "WHERE r.id=? AND r.account_id=? AND r.epoch=? AND m.created>? AND m.created<=? "
        "AND NOT EXISTS(SELECT 1 FROM revision_turns t JOIN messages newer "
        "ON newer.account_id=t.account_id AND newer.event_id=t.event_id AND newer.role='user' "
        "WHERE t.account_id=r.account_id AND t.revision_id=r.id AND newer.id>m.id)",
        (revision_id, account_id, job["epoch"], store.clock() - 86400, store.clock()),
    ).fetchone()
    binding = job["args"].get("messages_binding")
    if (
        source is not None
        and current_db(db, account_id, source["event_id"])
        and source["fingerprint"] == hashlib.sha256(source["content"].encode()).hexdigest()
    ):
        try:
            plan = date_only_plan(
                {
                    "original": original,
                    "state": source["state"],
                    "current_event": current_event,
                    "date_source": source_turn(db, account_id, source["event_id"]),
                    "studio_date_clause": studio_date_repair.persisted_clause(
                        db, account_id, job["epoch"], source["event_id"], source["content"]
                    ),
                },
                source["content"],
                exact=True,
            )
        except ProviderError as error:
            if error.code not in {
                "revision-weekday-date-conflict",
                "revision-week-boundary-ambiguous",
                "revision-week-intake-ambiguous",
                "revision-daylight-time-ambiguous",
                "revision-duration-needs-clarification",
            }:
                raise
            reply = clarification_reply({"original": original}, date_clarification(error), trusted=True)
            plan = None
        if current_event is not None and plan:
            previous = original["args"]["arguments"]
            desired = plan["action"]["arguments"]
            same_window = desired["timezone"] == previous.get("timezone") and all(
                datetime.fromisoformat(desired[key])
                == datetime.fromisoformat(previous[key].replace("Z", "+00:00"))
                for key in ("start", "end")
            )
            if not same_window:
                reply = "The current timing changes the proposed move. Please give the exact date, time and time zone for a new request."
                plan = None
        messages = pilot.messages.get(account_id)
        # Reconciliation may verify the old effect, but never silently switch
        # a local-only action into carrier review. A fresh local turn can
        # propose its replacement after reconciliation.
        if (
            plan
            and "local_review" not in original["args"]
            and (binding is None or messages is not None and messages.current(binding))
        ):
            action = plan["action"]
            name, args = action["name"], action["arguments"]
            capability = pilot.capabilities.get(name)
            if capability is not None and len(name + encode(args)) <= 1000:
                try:
                    validate_arguments(capability["parameters"], args)
                except ProviderError:
                    reply += " Please confirm the exact replacement details."
                else:
                    replacement = store.propose_from_channel(
                        account_id,
                        source["event_id"],
                        name,
                        args,
                        current=lambda: current_db(db, account_id, source["event_id"]),
                        source="voice" if job["args"].get("voice_review_native") else "Calendar correction",
                        revision_id=revision_id,
                        current_calendar_event=current_event,
                        messages_binding=binding,
                        _db=db,
                    )
                    if replacement:
                        result["replacement_id"], reply = replacement, None
    if not store.finish(job, "verified", result=result, reply=reply, _db=db):
        raise ProviderError("revision-reconciliation-expired")


def _refresh_stale_calendar(pilot, job, original, current):
    from .google import GoogleConnector
    from .presence import current_db

    store, account_id = pilot.store, job["account_id"]
    revision_id, binding = job["args"]["revision_id"], job["args"].get("messages_binding")

    def authorized():
        if not current() or not pilot.messages_binding_current(account_id, binding):
            return False
        with store.read_db() as db:
            focus = db.execute(
                "SELECT r.event_id FROM revision_focus f JOIN action_revisions r ON r.id=f.revision_id "
                "WHERE f.account_id=? AND r.id=?",
                (account_id, revision_id),
            ).fetchone()
            return focus is not None and current_db(db, account_id, focus[0])

    if pilot.connector is None:
        raise ProviderError("revision-connection-not-configured")
    with pilot.connected(account_id) as connector:
        if not isinstance(connector, GoogleConnector):
            raise ProviderError("revision-calendar-refresh-unavailable")
        snapshot = connector.current_event_for_date_review(original["args"]["arguments"], authorized)
    observed_at = utc(store.clock())
    with store.db() as db:
        db.execute("BEGIN IMMEDIATE")
        if not authorized():
            raise ProviderError("revision-reconciliation-expired")
        _finish_reconciliation(
            pilot,
            db,
            job,
            original,
            result={
                "revision_id": revision_id,
                "original_task": original["id"],
                "calendar_snapshot": {
                    "provider": "google",
                    "retrieved_at": observed_at,
                    "calendar_id": snapshot["calendar_id"],
                    "event_id": snapshot["event_id"],
                    "etag": snapshot["etag"],
                },
            },
            reply="I checked the current booking. Please repeat the exact date change for a fresh review.",
            current_event=snapshot,
        )


def reconcile(pilot, job):
    """Read-only recovery of an immutable original operation; never execute()."""
    store = pilot.store
    revision_id = job["args"]["revision_id"]

    def current():
        with store.db() as db:
            row = db.execute(
                "SELECT target_id FROM action_revisions WHERE id=? AND account_id=? AND epoch=? "
                "AND state='reconcile-required'",
                (revision_id, job["account_id"], job["epoch"]),
            ).fetchone()
            scoped = row is not None and not private_action(db, job["account_id"], row["target_id"])
        return scoped and store.current(job)

    if not current():
        raise ProviderError("revision-reconciliation-expired")
    with store.db() as db:
        target_id = db.execute(
            "SELECT target_id FROM action_revisions WHERE id=?", (revision_id,)
        ).fetchone()[0]
    original = store.task(target_id)
    if stale_calendar_update(original):
        _refresh_stale_calendar(pilot, job, original, current)
        return
    from .contracts import Evidence

    if original["state"] == "verified" and receipt_matches(original, original["result"]):
        evidence = Evidence(**original["result"])
    else:
        if pilot.connector is None:
            raise ProviderError("revision-connection-not-configured")
        with pilot.connected(job["account_id"]) as connector:
            try:
                exact_reply = original["args"].get("gmail_reply_source")
                exact_reschedule = original["args"].get("calendar_reschedule_source")
                if exact_reply is not None or exact_reschedule is not None:
                    from .google import GoogleConnector

                    if not isinstance(connector, GoogleConnector):
                        raise ProviderError("reply-source-connector-unavailable")
                evidence = connector.reconcile(
                    original["args"]["name"],
                    original["args"]["arguments"],
                    original["id"],
                    current,
                    **({"expected_reply_source": exact_reply} if exact_reply is not None else {}),
                    **(
                        {"expected_reschedule_source": exact_reschedule}
                        if exact_reschedule is not None
                        else {}
                    ),
                )
            except ProviderError as error:
                from .google import GoogleConnector

                proof = {
                    "operation-not-recorded": (
                        "no-connector-write-reservation",
                        "google-write-journal-not-reserved",
                    ),
                    "operation-not-submitted": ("google-write-not-submitted", "google-final-request-refused"),
                    "operation-rate-limited": ("google-rate-limited", "google-write-rate-limited"),
                }.get(error.code)
                if proof is None or not isinstance(connector, GoogleConnector):
                    raise
                reason, source = proof
                rejected = error.code == "operation-rate-limited"
                state = "failed" if rejected else "cancelled"
                dispatch = {"dispatch": "rate-limited"} if rejected else None
                # The connector proof and the permanently fenced lease let a new review proceed.
                with store.db() as db:
                    db.execute("BEGIN IMMEDIATE")
                    if not current():
                        raise ProviderError("revision-reconciliation-expired")
                    live = db.execute("SELECT state,result FROM tasks WHERE id=?", (target_id,)).fetchone()
                    if live[0] == "running":
                        raise ProviderError("revision-original-still-running", retryable=True)
                    if live[0] == "verified":
                        raise ProviderError("revision-original-outcome-changed", retryable=True)
                    store._cancel(db, job["account_id"], target_id)
                    db.execute(
                        "UPDATE tasks SET state=?,approved_until=NULL,error=?,result=? WHERE id=?",
                        (state, reason, encode(dispatch) if rejected else live["result"], target_id),
                    )
                    db.execute(
                        "UPDATE action_revisions SET state='ready',error=NULL WHERE id=?", (revision_id,)
                    )
                    db.execute("DELETE FROM revision_holds WHERE revision_id=?", (revision_id,))
                    db.execute(
                        "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,?,?,?)",
                        (
                            job["account_id"],
                            target_id,
                            "dispatch-rejected" if rejected else "not-dispatched",
                            encode({"revision_id": revision_id, "proof": source}),
                            store.clock(),
                        ),
                    )
                    _finish_reconciliation(
                        pilot,
                        db,
                        job,
                        original | {"state": state, "result": dispatch},
                        result={
                            "revision_id": revision_id,
                            "original_task": target_id,
                            "write_attempted": rejected,
                        },
                        reply=(
                            "Google rejected the original request because of a rate limit. The correction still needs a new review."
                            if rejected
                            else "The original action wasn't dispatched, and its proposal is cancelled. The correction still needs a new review."
                        ),
                    )
                return
    if not receipt_matches(original, evidence):
        raise ProviderError("revision-reconciliation-unverified", uncertain=True)
    with store.db() as db:
        db.execute("BEGIN IMMEDIATE")
        if not current():
            raise ProviderError("revision-reconciliation-expired")
        live = db.execute("SELECT state FROM tasks WHERE id=?", (target_id,)).fetchone()
        if live[0] == "running":
            raise ProviderError("revision-original-still-running", retryable=True)
        db.execute(
            "UPDATE tasks SET state='verified',result=?,error=NULL,lease=NULL WHERE id=?",
            (encode(evidence.as_dict()), target_id),
        )
        db.execute(
            "UPDATE action_revisions SET state='effect-verified',error=NULL WHERE id=?", (revision_id,)
        )
        db.execute("DELETE FROM revision_holds WHERE revision_id=?", (revision_id,))
        db.execute(
            "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,'verified',?,?)",
            (
                job["account_id"],
                target_id,
                encode({"reconciled": True, "revision_id": revision_id}),
                store.clock(),
            ),
        )
        _finish_reconciliation(
            pilot,
            db,
            job,
            original | {"state": "verified", "result": evidence.as_dict()},
            result={"revision_id": revision_id, "original_task": target_id, "original_verified": True},
            reply="I've verified the original action. The correction still needs its own review; I haven't applied a replacement.",
        )
