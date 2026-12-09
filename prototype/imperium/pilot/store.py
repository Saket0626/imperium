"""Transactional account, conversation, permission and work journal.

Provider calls happen outside transactions. A durable issuing marker fences
non-idempotent writes; a dead worker leaves an uncertain action, never a retry.
"""

from contextlib import contextmanager, nullcontext
from datetime import datetime, timezone
import hashlib
import hmac
import json
from pathlib import Path
import re
import secrets
import sqlite3
import time
from zoneinfo import ZoneInfo

from .bandwidth import bandwidth_sms_parts as bandwidth_sms_parts, fits_trial_sms, valid_retry_deadline
from .profiles import is_style_preview_reply
from .provider_time import fresh_provider_time, parse_provider_time
from .read_providers import BY_OPERATION, READ_PROVIDERS, READ_OPERATIONS, read_target
from .sqlite_reads import read_connection


JOURNAL_REFERENCE = "Earlier work update. Read task.status for the current saved result."
_GOOGLE_READ_NOTICES = {"gmail.read", "gmail.search", "calendar.list", "calendar.availability"}
_EXTERNAL_READ_NOTICES = READ_OPERATIONS
_READ_PROVIDER_OPERATIONS = {spec.namespace: spec.operations for spec in READ_PROVIDERS}
_READ_PROVIDER_NAMES = {spec.namespace: spec.provider for spec in READ_PROVIDERS}
EXACT_REVIEW_COMMAND = re.compile(r"(approve|cancel)\s+([a-f0-9]{32})", re.IGNORECASE)
HOME_DRAFT_REFERENCE = (
    "An earlier owner turn stored a home draft. Its payload stays in the private draft view."
)
HOME_STATUS_REFERENCE = (
    "Earlier Company update. Use company.home_status for the current saved home draft status."
)
STYLE_PREVIEW_REFERENCE = (
    "Earlier illustrative style preview. Use current calendar evidence and confirm the contact for real work."
)
VOICE_HANDOFF_TTL = 120
GOOGLE_RECHECK_TTL = 90
GOOGLE_RECHECK_LEASE = 60
VOICE_HANDOFF_KEY = "voice-handoff:"
VOICE_HANDOFF_DELIVERED_WITHOUT_ROUTE = "delivered-route-unavailable"
VOICE_HANDOFF_DELIVERED_WITHOUT_QUESTION = "delivered-question-unavailable"
VOICE_HANDOFF_DELIVERED_WITHOUT_RECIPIENT = "delivered-recipient-unavailable"
VOICE_HANDOFF_STALE_QUESTION_REPLIES = {
    VOICE_HANDOFF_DELIVERED_WITHOUT_QUESTION: "text_handoff_question_unavailable",
    VOICE_HANDOFF_DELIVERED_WITHOUT_RECIPIENT: "text_handoff_recipient_unavailable",
}
APPROVAL_SECONDS = 600
ACTION_EXPIRED_BEFORE_DISPATCH = "action-expired-before-dispatch"
REVIEW_CONTACT_STALE = "review-contact-stale"
_BANDWIDTH_PENDING_ID_LIMIT = 4
# A prior build could queue approvals that would expire before an unissued lead task was due.
_APPROVAL_CANDIDATE = (
    "(t.state='proposed' OR (t.state='waiting' AND t.stage='ready' AND t.attempts=0 "
    "AND t.approved_until<=t.due AND json_type(t.args,'$.lead_workflow')='object'))"
)
OPT_OUT_WORDS = {"STOP", "STOPALL", "UNSUBSCRIBE", "CANCEL", "END", "QUIT"}
_NO_PROVIDER_TIME = object()
LEGACY_APPROVAL_NOTICES = (
    "Approval recorded. I will recheck permission before proceeding.",
    "Approval recorded. Permission will be checked before dispatch.",
    "Approved. I'll check current permissions and run it.",
)


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def identity(*parts):
    return hashlib.sha256(encode(parts).encode()).hexdigest()[:32]


def utc(now):
    return datetime.fromtimestamp(now, timezone.utc).isoformat()


def review_delivery_parts(db, account_id, task_id):
    return db.execute(
        "SELECT state,json_extract(result,'$.retrieved_at'),imessage_native_required FROM tasks "
        "WHERE account_id=? AND sms_review_action=?",
        (account_id, task_id),
    ).fetchall()


def _handoff_question_current(db, account_id, args, now):
    if "site_phone_grant" in args:
        from .site_phone import active
        if not active(db,account_id,args["site_phone_grant"],now):
            return False
    if "signup_source" in args:
        return db.execute(
            "SELECT 1 FROM signup_link l JOIN accounts a ON a.id=l.account_id AND a.epoch=l.epoch "
            "WHERE a.id=? AND a.enabled=1 AND a.provisioned=1 AND l.sms_enabled=1 AND l.floor<? "
            "AND NOT EXISTS(SELECT 1 FROM company_state WHERE account_id=a.id AND enabled=1)",
            (account_id, args["signup_source"])).fetchone() is not None
    if proof := args.get("mail_handoff"):
        from .contacts import mail_handoff_current

        return mail_handoff_current(db, account_id, proof, args.get("body"), now)
    if proof := args.get("calendar_handoff", args.get("calendar_guest_handoff")):
        from .calendar_plan import calendar_handoff_current

        return calendar_handoff_current(db, account_id, proof, now)
    return True


def pending_bandwidth_receipt_ids(db, account_id, operation, attempt):
    return {
        row[0]
        for row in db.execute(
            "SELECT DISTINCT json_extract(detail,'$.external_id') FROM activity "
            "WHERE account_id=? AND task_id=? AND event='provider-boundary' "
            "AND json_extract(detail,'$.provider')='bandwidth' "
            "AND json_extract(detail,'$.phase')='terminal-held' AND json_extract(detail,'$.attempt')=? "
            "LIMIT ?",
            (account_id, operation, attempt, _BANDWIDTH_PENDING_ID_LIMIT),
        )
    }


def _legacy_review_action(db, task):
    """Recover the proposal for queued reviews saved before SMS carried the link."""
    parent = task["parent"]
    if parent is None or task["args"].get("queued_action"):
        return None
    account_id, epoch = task["account_id"], task["epoch"]
    body = task["args"].get("body")
    if not isinstance(body, str):
        return None
    if task["id"] == identity(account_id, "sms", parent + ":review"):
        return parent  # The exact review issued from voice uses this key.
    if task["id"] == identity(account_id, "sms", parent + ":reply"):
        source = db.execute(
            "SELECT json_extract(result,'$.action') FROM tasks WHERE id=? AND account_id=? "
            "AND epoch=? AND kind='conversation' AND state='verified' AND json_valid(result)",
            (parent, account_id, epoch),
        ).fetchone()
        if source and isinstance(source[0], str) and re.fullmatch(r"[a-f0-9]{32}", source[0]):
            return source[0] if f"Reply APPROVE {source[0]} " in body else None
    elif (
        f"Reply APPROVE {parent} " in body
        and db.execute(
            "SELECT 1 FROM tasks WHERE id=? AND account_id=? AND epoch=? AND kind='action'",
            (parent, account_id, epoch),
        ).fetchone()
    ):
        return parent  # Older home and lead approval prompts keep the action as their parent.
    return None


def expire_carrier_sessions(db, account_id):
    """Retire existing call IDs without allowing old callbacks to reopen them."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='voice_sessions'").fetchone():
        return False
    db.execute("UPDATE voice_sessions SET expires=0 WHERE account_id=?", (account_id,))
    return True


def _reply_digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _action_digest(account_id, task_id, arguments):
    return hashlib.sha256(encode((account_id, task_id, arguments)).encode()).hexdigest()


def _review_footer(action_id):
    return f"\nReply APPROVE {action_id} for this exact action, or CANCEL {action_id}."


def _has_recipient_revision(args):
    proof = args.get("mail_literal")
    return isinstance(proof, dict) and isinstance(proof.get("recipient_revision_id"), str)


def _record_provider_time(db, account_id, event_id, column, sent_at):
    if column is not None:
        db.execute(
            f"UPDATE receipts SET {column}=? WHERE account_id=? AND event_id=?",
            (sent_at, account_id, event_id),
        )


def review_text(
    name,
    arguments,
    action_id,
    queued,
    preferences,
    source=None,
    *,
    review_destination=False,
    legacy_json=False,
    review_format=None,
):
    """Presentation surrounds the exact proposed payload; it cannot alter it."""
    from .profiles import render_event
    from .receipts import review_details

    label = {
        "gmail.send": "Send an email",
        "gmail.reply": "Reply to an email",
        "gmail.search": "Search email",
        "gmail.read": "Read an email",
        "calendar.availability": "Check calendar availability",
        "calendar.list": "List calendar events",
        "calendar.create": "Create a calendar event",
        "calendar.update": "Update a calendar event",
        "canvas.courses.list": "List Canvas courses",
        "canvas.assignments.list": "List Canvas assignments",
        "drive.search": "Find Drive files by name prefix",
        "drive.metadata.get": "Check Drive file metadata",
        "docs.read": "Read a Docs first-tab body",
        "github.repository.get": "Check GitHub repository metadata",
        "github.issue.get": "Read a GitHub issue",
        "github.pull.get": "Read a GitHub pull request",
        "notion.page.read": "Read direct text of a Notion page",
        "microsoft.todo.lists.list": "List admitted Microsoft To Do task lists",
        "microsoft.todo.tasks.list": "Read tasks of an admitted Microsoft To Do list",
        "slack.channel.get": "Read admitted Slack channel metadata",
        "slack.messages.recent": "Read one recent Slack message page",
        "sheets.metadata.get": "Read exact spreadsheet metadata",
        "sheets.range.read": "Read bounded spreadsheet entered values",
        "reminder.create": "Create a reminder",
        "briefing.schedule": "Schedule a briefing",
    }.get(name, name)
    if queued:
        return render_event("queued", label + ".", preferences=preferences)
    if review_format is not None:
        from .native_mail_review import VERSION, details as native_details

        details = native_details(name, arguments)
        if review_format != VERSION or legacy_json or details is None:
            raise ValueError("invalid-native-mail-review-format")
    else:
        details = None if legacy_json else review_details(name, arguments)
    exact = label + ":\n" + (details or encode(arguments))
    if source:
        exact += "\nRequested by " + source + "."
    if review_destination:
        exact += "\nCheck the exact destination before approving."
    exact += _review_footer(action_id)
    return render_event("proposed", exact, preferences=preferences)


def _native_review_format(db, account_id, source, name, args):
    """Select a version only for a timestamped authenticated native text turn."""
    from .native_mail_review import VERSION, details
    from .provider_time import fresh_provider_time

    binding = source.get("messages_binding")
    event = source.get("event_id")
    if (
        not isinstance(binding, str)
        or re.fullmatch(r"(?:[a-f0-9]{32}|[a-f0-9]{64}):[a-f0-9]{64}", binding) is None
        or not isinstance(event, str)
        or not isinstance(source.get("text"), str)
        or details(name, args) is None
    ):
        return {}
    receipt = db.execute(
        "SELECT created,digest,rcs_sent_at,imessage_sent_at,bandwidth_created_at,telegram_sent_at "
        "FROM receipts WHERE account_id=? AND event_id=?",
        (account_id, event),
    ).fetchone()
    if receipt is None or receipt["digest"] != _reply_digest(source["text"]):
        return {}
    if receipt["bandwidth_created_at"] is not None or receipt["telegram_sent_at"] is not None:
        return {}
    times = [
        (prefix, receipt[column])
        for prefix, column in (("rcs:", "rcs_sent_at"), ("imessage:", "imessage_sent_at"))
        if receipt[column] is not None
    ]
    if (
        len(times) != 1
        or not event.startswith(times[0][0])
        or not fresh_provider_time(times[0][1], receipt["created"])
    ):
        return {}
    return {"review_format": VERSION}


def _native_review_matches(db, account_id, action_id, envelope):
    """Require the exact versioned review and its original native conversation."""
    from .native_mail_review import VERSION
    from .profiles import PRESETS

    if envelope.get("review_format") != VERSION:
        return None
    origin = db.execute(
        "SELECT p.id,p.args,p.result,p.epoch FROM tasks a JOIN tasks p ON p.id=a.parent "
        "WHERE a.account_id=? AND a.id=? AND p.account_id=a.account_id AND p.epoch=a.epoch "
        "AND p.kind='conversation' AND p.state='verified'",
        (account_id, action_id),
    ).fetchone()
    if origin is None:
        return None
    source, result = json.loads(origin["args"]), json.loads(origin["result"] or "null")
    name, args = envelope.get("name"), envelope.get("arguments")
    binding = envelope.get("messages_binding")
    if (
        not isinstance(result, dict)
        or result.get("action") != action_id
        or source.get("messages_binding") != binding
        or _native_review_format(db, account_id, source, name, args) != {"review_format": VERSION}
    ):
        return None
    reply = result.get("reply")
    if not isinstance(reply, str) or not any(
        reply
        == review_text(
            name,
            args,
            action_id,
            False,
            {"communication": {"wording_profile": profile}},
            review_destination=envelope.get("review_policy") == "owner-mail-destination-v1",
            review_format=VERSION,
        )
        for profile in PRESETS
    ):
        return None
    journal = db.execute(
        "SELECT content FROM messages WHERE account_id=? AND event_id=? AND role='assistant'",
        (account_id, origin["id"]),
    ).fetchone()
    parts = db.execute(
        "SELECT id,parent,sms_previous,epoch,args FROM tasks "
        "WHERE account_id=? AND sms_review_action=? AND kind='sms'",
        (account_id, action_id),
    ).fetchall()
    if journal is None or journal[0] != reply or len(parts) != 1:
        return None
    part = parts[0]
    payload = json.loads(part["args"])
    if (
        part["id"] != identity(account_id, "sms", origin["id"] + ":reply")
        or part["parent"] != action_id
        or part["sms_previous"] is not None
        or part["epoch"] != origin["epoch"]
        or payload.get("messages_binding") != binding
        or payload.get("body") != reply
    ):
        return None
    return "RCS" if source["event_id"].startswith("rcs:") else "iMessage"


def _legacy_review_matches(db, proposal, arguments):
    """Compare the proposal to its original persisted review before binding approval."""
    from .profiles import PRESETS

    action_id, account_id = proposal["id"], proposal["account_id"]
    name, payload = arguments.get("name"), arguments.get("arguments")
    if type(name) is not str or type(payload) is not dict or "review_format" in arguments:
        return False
    if len(name + encode(payload)) > 1000:
        return False

    parent = proposal["parent"]
    conversation_reply = identity(account_id, "sms", parent + ":reply") if parent else None
    rows = db.execute(
        "SELECT id,sms_previous,state,json_extract(args,'$.body') AS body,"
        "json_extract(args,'$.messages_binding') AS binding FROM tasks "
        "WHERE account_id=? AND kind='sms' AND epoch=? AND "
        "(sms_review_action=? OR (sms_review_action IS NULL AND (parent=? OR id=?))) LIMIT 257",
        (account_id, proposal["epoch"], action_id, action_id, conversation_reply),
    ).fetchall()
    if not rows or len(rows) > 256:
        return False
    binding = arguments.get("messages_binding")
    by_previous = {}
    for row in rows:
        if (
            row["sms_previous"] in by_previous
            or row["binding"] != binding
            or row["state"] not in {"delivered", "submitted"}
            or type(row["body"]) is not str
        ):
            return False
        by_previous[row["sms_previous"]] = (row["id"], row["body"])
    previous, bodies = None, []
    while previous in by_previous:
        previous, body = by_previous.pop(previous)
        bodies.append(body)
    if by_previous:
        return False

    sources = db.execute(
        "SELECT DISTINCT json_extract(detail,'$.source') FROM activity "
        "WHERE account_id=? AND task_id=? AND event='channel-proposal' LIMIT 2",
        (account_id, action_id),
    ).fetchall()
    if len(sources) > 1 or (sources and type(sources[0][0]) is not str):
        return False
    source = sources[0][0] if sources else None
    if (
        source is None
        and db.execute(
            "SELECT 1 FROM home_drafts WHERE account_id=? AND review_id=?", (account_id, action_id)
        ).fetchone()
    ):
        source = "owner home draft"

    for profile in PRESETS:
        preferences = {"communication": {"wording_profile": profile}}
        for legacy_json in (False, True):
            text = review_text(
                name,
                payload,
                action_id,
                False,
                preferences,
                source,
                review_destination=arguments.get("review_policy") == "owner-mail-destination-v1",
                legacy_json=legacy_json,
            )
            if proposal["sms_provider"] == "bandwidth" and binding is None:
                if bodies == bandwidth_sms_parts(text) or bodies == bandwidth_sms_parts(
                    text, wrap_words=False
                ):
                    return True
            elif bodies == [text]:
                return True
    return False


def _has_lead_actions(db):
    return (
        db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='lead_actions'").fetchone()
        is not None
    )


def _lead_approval_problem(db, proposal, arguments, deadline):
    if not _has_lead_actions(db):
        return "approval_payload_unverified"
    lead = db.execute(
        "SELECT action,due FROM lead_actions WHERE account_id=? AND task_id=?",
        (proposal["account_id"], proposal["id"]),
    ).fetchone()
    exact = {"name": arguments.get("name"), "arguments": arguments.get("arguments")}
    if lead is None or lead["action"] != encode(exact) or lead["due"] != proposal["due"]:
        return "approval_payload_unverified"
    if lead["due"] >= deadline:
        return "approval_too_early"
    return None


SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
 id TEXT PRIMARY KEY, owner TEXT NOT NULL, number TEXT NOT NULL UNIQUE,
 provider_account TEXT NOT NULL, timezone TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 0,
 epoch INTEGER NOT NULL DEFAULT 0, preferences TEXT NOT NULL, link_hash TEXT,
 link_until REAL, provisioned INTEGER NOT NULL DEFAULT 0, created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS receipts (
 account_id TEXT NOT NULL REFERENCES accounts(id), event_id TEXT NOT NULL,
 digest TEXT NOT NULL, created REAL NOT NULL, bandwidth_created_at REAL, rcs_sent_at REAL, imessage_sent_at REAL, telegram_sent_at REAL,
 PRIMARY KEY(account_id,event_id)
);
CREATE TABLE IF NOT EXISTS messages (
 id INTEGER PRIMARY KEY, account_id TEXT NOT NULL REFERENCES accounts(id),
 event_id TEXT NOT NULL, role TEXT NOT NULL, content TEXT NOT NULL, created REAL NOT NULL,
 intake_timezone TEXT, prior_message_id INTEGER, journal_reply INTEGER NOT NULL DEFAULT 0,
 UNIQUE(account_id,event_id,role)
);
CREATE TABLE IF NOT EXISTS memories (
 account_id TEXT NOT NULL REFERENCES accounts(id), name TEXT NOT NULL, content TEXT NOT NULL,
 source TEXT NOT NULL, updated REAL NOT NULL, PRIMARY KEY(account_id,name)
);
CREATE TABLE IF NOT EXISTS explicit_owner_memories (
 account_id TEXT NOT NULL, name TEXT NOT NULL, fingerprint TEXT NOT NULL,
 PRIMARY KEY(account_id,name), FOREIGN KEY(account_id,name) REFERENCES memories(account_id,name) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS mail_contacts (
 account_id TEXT NOT NULL REFERENCES accounts(id), alias_key TEXT NOT NULL,
 name TEXT NOT NULL, address TEXT NOT NULL, revision TEXT NOT NULL,
 confirmed REAL NOT NULL, expires REAL, PRIMARY KEY(account_id,alias_key)
);
CREATE TABLE IF NOT EXISTS grants (
 account_id TEXT NOT NULL REFERENCES accounts(id), capability TEXT NOT NULL,
 constraints_json TEXT NOT NULL, expires REAL NOT NULL, PRIMARY KEY(account_id,capability)
);
CREATE TABLE IF NOT EXISTS google_connection_changes (
 account_id TEXT PRIMARY KEY REFERENCES accounts(id), publication_id TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tasks (
 id TEXT PRIMARY KEY, account_id TEXT NOT NULL REFERENCES accounts(id), kind TEXT NOT NULL,
 args TEXT NOT NULL, state TEXT NOT NULL, due REAL NOT NULL, created REAL NOT NULL,
 expires REAL NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, lease TEXT, lease_until REAL,
 stage TEXT NOT NULL DEFAULT 'ready', epoch INTEGER NOT NULL, approved_until REAL, approval_binding TEXT, action_digest TEXT,
 result TEXT, error TEXT, parent TEXT, urgency TEXT NOT NULL DEFAULT 'routine', category TEXT
);
CREATE INDEX IF NOT EXISTS task_queue ON tasks(state,due);
CREATE INDEX IF NOT EXISTS tasks_verified_calendar_updates
 ON tasks(account_id,epoch,json_extract(args,'$.arguments.event_id'))
 WHERE kind='action' AND state='verified' AND json_extract(args,'$.name')='calendar.update';
CREATE TABLE IF NOT EXISTS voice_handoff_reuses (
 account_id TEXT NOT NULL REFERENCES accounts(id), event_id TEXT NOT NULL,
 task_id TEXT NOT NULL REFERENCES tasks(id), PRIMARY KEY(account_id,event_id)
);
CREATE TABLE IF NOT EXISTS schedules (
 id TEXT PRIMARY KEY, account_id TEXT NOT NULL REFERENCES accounts(id), kind TEXT NOT NULL,
 args TEXT NOT NULL, local_time TEXT, next_at REAL NOT NULL, enabled INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS usage (
 id INTEGER PRIMARY KEY, account_id TEXT NOT NULL, task_id TEXT NOT NULL,
 provider TEXT NOT NULL, units REAL, unit TEXT NOT NULL, cost TEXT, currency TEXT,
 latency_ms REAL, outcome TEXT NOT NULL, created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS bandwidth_sms_limits (
 provider_account TEXT PRIMARY KEY, retry_not_before REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS activity (
 id INTEGER PRIMARY KEY, account_id TEXT NOT NULL, task_id TEXT,
 event TEXT NOT NULL, detail TEXT NOT NULL, created REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS sms_boundary_activity ON activity(account_id,task_id)
 WHERE event='provider-boundary';
CREATE INDEX IF NOT EXISTS voice_mail_question_activity ON activity(account_id,task_id)
 WHERE event='voice-mail-recipient-question';
CREATE INDEX IF NOT EXISTS contact_update_activity ON activity(account_id,created)
 WHERE event='preferences-updated';
CREATE INDEX IF NOT EXISTS action_cancellation_activity ON activity(account_id,task_id)
 WHERE event='cancellation-requested';
CREATE INDEX IF NOT EXISTS briefing_verified_activity ON activity(account_id,created DESC,id DESC)
 WHERE event='verified';
CREATE TABLE IF NOT EXISTS runtime_status (name TEXT PRIMARY KEY, last_seen REAL NOT NULL);
CREATE TABLE IF NOT EXISTS owner_action_links (
 account_id TEXT NOT NULL REFERENCES accounts(id), event_id TEXT NOT NULL,
 action_id TEXT NOT NULL REFERENCES tasks(id), PRIMARY KEY(account_id,event_id)
);
CREATE INDEX IF NOT EXISTS owner_action_by_task ON owner_action_links(account_id,action_id);
CREATE TABLE IF NOT EXISTS action_revisions (
 id TEXT PRIMARY KEY, account_id TEXT NOT NULL REFERENCES accounts(id),
 event_id TEXT NOT NULL, fingerprint TEXT NOT NULL, epoch INTEGER NOT NULL,
 target_id TEXT REFERENCES tasks(id), state TEXT NOT NULL, created REAL NOT NULL,
 replacement_id TEXT REFERENCES tasks(id), error TEXT, UNIQUE(account_id,event_id)
);
CREATE INDEX IF NOT EXISTS action_revision_replacement ON action_revisions(account_id,replacement_id);
CREATE TABLE IF NOT EXISTS revision_holds (
 revision_id TEXT NOT NULL REFERENCES action_revisions(id),
 target_id TEXT NOT NULL REFERENCES tasks(id), PRIMARY KEY(revision_id,target_id)
);
CREATE TABLE IF NOT EXISTS revision_turns (
 account_id TEXT NOT NULL REFERENCES accounts(id), event_id TEXT NOT NULL,
 revision_id TEXT NOT NULL REFERENCES action_revisions(id), PRIMARY KEY(account_id,event_id)
);
CREATE TABLE IF NOT EXISTS revision_focus (
 account_id TEXT PRIMARY KEY REFERENCES accounts(id), revision_id TEXT REFERENCES action_revisions(id)
);
"""


class Store:
    def __init__(self, path, *, clock=time.time, db_timeout=10):
        self.path, self.clock = str(path), clock
        self._db_timeout = db_timeout
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with self.db() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)
            from .presence import SCHEMA as COMPANY_SCHEMA
            from .presence import repair_company_context_queue

            db.executescript(COMPANY_SCHEMA)
            from .privacy import SCHEMA as PRIVACY_SCHEMA
            from .privacy import repair_google_reply_caches

            db.executescript(PRIVACY_SCHEMA)
            from .company_controls import SCHEMA as COMPANY_CONTROLS_SCHEMA
            from .company_controls import repair_checkin_routes

            db.executescript(COMPANY_CONTROLS_SCHEMA)
            from .studio_conversation_focus import SCHEMA as FOCUS_SCHEMA

            db.executescript(FOCUS_SCHEMA)
            from .studio_conversation_lanes import SCHEMA as LANES_SCHEMA

            db.executescript(LANES_SCHEMA)
            from .studio_reference_shelf import SCHEMA as REFERENCE_SHELF_SCHEMA

            db.executescript(REFERENCE_SHELF_SCHEMA)
            from .studio_offline_library import SCHEMA as OFFLINE_LIBRARY_SCHEMA

            db.executescript(OFFLINE_LIBRARY_SCHEMA)
            from .studio_offline_handoff import SCHEMA as OFFLINE_HANDOFF_SCHEMA

            db.executescript(OFFLINE_HANDOFF_SCHEMA)
            from .studio_company_routine import SCHEMA as COMPANY_ROUTINE_SCHEMA

            db.executescript(COMPANY_ROUTINE_SCHEMA)

            from .studio_company_reflection import SCHEMA as COMPANY_REFLECTION_SCHEMA

            db.executescript(COMPANY_REFLECTION_SCHEMA)
            from .studio_local_checklist import SCHEMA as LOCAL_CHECKLIST_SCHEMA

            db.executescript(LOCAL_CHECKLIST_SCHEMA)
            from .studio_reminder_series import SCHEMA as REMINDER_SERIES_SCHEMA

            db.executescript(REMINDER_SERIES_SCHEMA)
            from .calendar_offer_conversation import SCHEMA as CALENDAR_OFFER_CONVERSATION_SCHEMA

            db.executescript(CALENDAR_OFFER_CONVERSATION_SCHEMA)
            # Serialize additive migrations across independently starting roles.
            db.execute("BEGIN IMMEDIATE")
            for table, name, declaration in (
                ("accounts", "sms_provider", "TEXT NOT NULL DEFAULT 'twilio'"),
                ("accounts", "number_verify_hash", "TEXT"),
                ("accounts", "number_verify_until", "REAL"),
                ("tasks", "sms_previous", "TEXT"),
                ("tasks", "sms_review_action", "TEXT"),
                ("tasks", "native_message_id", "TEXT"),
                ("tasks", "imessage_native_required", "INTEGER NOT NULL DEFAULT 0"),
                ("tasks", "rcs_submit_phase", "TEXT"),
                ("tasks", "action_digest", "TEXT"),
                ("tasks", "approval_binding", "TEXT"),
                ("messages", "intake_timezone", "TEXT"),
                ("messages", "prior_message_id", "INTEGER"),
                ("messages", "journal_reply", "INTEGER NOT NULL DEFAULT 0"),
                ("receipts", "bandwidth_created_at", "REAL"),
                ("receipts", "rcs_sent_at", "REAL"),
                ("receipts", "imessage_sent_at", "REAL"),
                ("receipts", "telegram_sent_at", "REAL"),
                ("company_state", "selected_at", "REAL"),
                ("company_state", "link_changed_at", "REAL"),
                ("home_drafts", "edit_revision", "INTEGER NOT NULL DEFAULT 0"),
                ("home_drafts", "last_edit_request", "TEXT"),
                ("home_drafts", "copy_origin", "TEXT"),
                ("crew_priority_signals", "request_id", "TEXT"),
                ("google_disconnects", "cached_reads_cleared", "INTEGER NOT NULL DEFAULT 0"),
            ):
                columns = {row[1] for row in db.execute(f"PRAGMA table_info({table})")}
                if name not in columns:
                    db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {declaration}")
            db.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS tasks_native_message_id "
                "ON tasks(account_id,native_message_id) WHERE native_message_id IS NOT NULL"
            )
            db.execute(
                "CREATE INDEX IF NOT EXISTS tasks_review_delivery "
                "ON tasks(account_id,sms_review_action) WHERE sms_review_action IS NOT NULL"
            )
            db.execute(
                "CREATE INDEX IF NOT EXISTS tasks_rcs_open ON tasks(lease_until) "
                "WHERE kind='sms' AND state='uncertain' AND rcs_submit_phase='authorized'"
            )
            db.execute(
                "CREATE INDEX IF NOT EXISTS receipts_bandwidth_time ON receipts(account_id,bandwidth_created_at) "
                "WHERE bandwidth_created_at IS NOT NULL"
            )
            db.execute(
                "CREATE INDEX IF NOT EXISTS receipts_rcs_time ON receipts(account_id,rcs_sent_at) "
                "WHERE rcs_sent_at IS NOT NULL"
            )
            db.execute(
                "CREATE INDEX IF NOT EXISTS receipts_imessage_time ON receipts(account_id,imessage_sent_at) "
                "WHERE imessage_sent_at IS NOT NULL"
            )
            db.execute(
                "CREATE INDEX IF NOT EXISTS receipts_telegram_time ON receipts(account_id,telegram_sent_at) "
                "WHERE telegram_sent_at IS NOT NULL"
            )
            repair_google_reply_caches(db)
            repair_checkin_routes(db)
            repair_company_context_queue(db, self.clock())
            self._migrate_read_admissions(db)
            from .tasks_create_admission import migrate as migrate_tasks_create

            migrate_tasks_create(db)
            from .todo_create_admission import migrate as migrate_todo_create

            migrate_todo_create(db)
            from .tasks_reschedule_admission import migrate as migrate_tasks_reschedule

            migrate_tasks_reschedule(db)
            from .tasks_completion_admission import migrate as migrate_tasks_completion

            migrate_tasks_completion(db)

    @contextmanager
    def db(self, *, timeout=None):
        db = sqlite3.connect(self.path, timeout=self._db_timeout if timeout is None else timeout)
        try:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA synchronous=FULL")
            with db:
                yield db
        finally:
            db.close()

    def read_db(self, *, timeout=None, snapshot=True):
        return read_connection(
            self.path, timeout=self._db_timeout if timeout is None else timeout, snapshot=snapshot
        )

    def account(self, account_id):
        with self.db() as db:
            row = db.execute("SELECT * FROM accounts WHERE id=?", (account_id,)).fetchone()
        if row is None:
            raise ValueError("unknown-account")
        result = dict(row)
        result["preferences"] = json.loads(result["preferences"])
        return result

    def intake_context(self, account_id, db=None):
        """Host-only interpretation boundary; no content, permissions or model fields."""
        with nullcontext(db) if db is not None else self.db() as db:
            row = db.execute(
                "SELECT timezone,(SELECT COALESCE(MAX(id),0) FROM messages WHERE account_id=?) "
                "FROM accounts WHERE id=?",
                (account_id, account_id),
            ).fetchone()
            if row is None:
                raise ValueError("unknown-account")
            return tuple(row)

    def heartbeat(self):
        with self.db() as db:
            db.execute("INSERT OR REPLACE INTO runtime_status VALUES('worker',?)", (self.clock(),))

    def worker_status(self):
        with self.db() as db:
            row = db.execute("SELECT last_seen FROM runtime_status WHERE name='worker'").fetchone()
        seen = row[0] if row else None
        return {"last_seen": seen, "recent": seen is not None and 0 <= self.clock() - seen < 150}

    def accounts(self):
        with self.db() as db:
            ids = [r[0] for r in db.execute("SELECT id FROM accounts ORDER BY id")]
        return [self.account(i) for i in ids]

    def register(self, account_id, owner, number, provider_account, zone, *, sms_provider="twilio"):
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", account_id):
            raise ValueError("invalid-account-id")
        if not all(re.fullmatch(r"\+[1-9][0-9]{7,14}", n) for n in (owner, number)) or owner == number:
            raise ValueError("invalid-phone-pair")
        if sms_provider not in {"twilio", "bandwidth"}:
            raise ValueError("invalid-sms-provider")
        provider_pattern = r"AC[0-9a-fA-F]{32}" if sms_provider == "twilio" else r"[1-9][0-9]{0,19}"
        if not isinstance(provider_account, str) or not re.fullmatch(provider_pattern, provider_account):
            raise ValueError("invalid-provider-account")
        ZoneInfo(zone)
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM accounts WHERE sms_provider='local'").fetchone():
                raise ValueError("crew-profile-database-mismatch")
            db.execute(
                "INSERT INTO accounts(id,owner,number,provider_account,timezone,preferences,created,sms_provider) "
                "VALUES(?,?,?,?,?,?,?,?)",
                (
                    account_id,
                    owner,
                    number,
                    provider_account,
                    zone,
                    encode({"timezone": zone}),
                    self.clock(),
                    sms_provider,
                ),
            )

    def set_provisioned(self, account_id, *, verified):
        with self.db() as db:
            db.execute(
                "UPDATE accounts SET provisioned=? WHERE id=? AND sms_provider!='local'",
                (int(verified), account_id),
            )
            self.retire_invalid_read_connections(account_id, _db=db)

    def register_local(self, account_id, zone):
        """Initialize one local identity in its dedicated Store, without a phone route."""
        if not re.fullmatch(r"crew-[a-z][a-z0-9_-]{0,31}", account_id):
            raise ValueError("invalid-crew-profile")
        ZoneInfo(zone)
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            accounts = db.execute("SELECT id,sms_provider FROM accounts").fetchall()
            if accounts:
                if len(accounts) != 1 or tuple(accounts[0]) != (account_id, "local"):
                    raise ValueError("crew-profile-database-mismatch")
                return
            db.execute(
                "INSERT INTO accounts(id,owner,number,provider_account,timezone,preferences,created,sms_provider,enabled) "
                "VALUES(?,'',?,'',?,?,?,'local',1)",
                (account_id, "local:" + account_id, zone, encode({"timezone": zone}), self.clock()),
            )

    def begin_number_verification(self, account_id):
        """Challenge an unverified Bandwidth route; only authenticated intake proves it."""
        code = secrets.token_hex(16)
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            account = db.execute(
                "SELECT sms_provider,provisioned,enabled FROM accounts WHERE id=?", (account_id,)
            ).fetchone()
            if not account or account["sms_provider"] != "bandwidth":
                raise ValueError("bandwidth-account-required")
            if account["provisioned"] or account["enabled"]:
                raise ValueError("unverified-inactive-account-required")
            db.execute(
                "UPDATE accounts SET number_verify_hash=?,number_verify_until=?,link_hash=NULL,link_until=NULL "
                "WHERE id=?",
                (hashlib.sha256(code.encode()).hexdigest(), self.clock() + 600, account_id),
            )
        return "VANCE VERIFY " + code

    def begin_link(self, account_id):
        code = secrets.token_hex(8)
        with self.db() as db:
            updated = db.execute(
                "UPDATE accounts SET link_hash=?,link_until=? WHERE id=? AND sms_provider!='local'",
                (hashlib.sha256(code.encode()).hexdigest(), self.clock() + 600, account_id),
            )
            if not updated.rowcount:
                raise ValueError("phone-profile-required")
        return "VANCE LINK " + code

    def _enqueue(
        self,
        db,
        account_id,
        kind,
        args,
        key,
        *,
        due=None,
        state="waiting",
        parent=None,
        approved_until=None,
        urgency="routine",
        category=None,
        expires=None,
        review_action=None,
        literal_sms=False,
    ):
        account = db.execute(
            "SELECT epoch,preferences,sms_provider FROM accounts WHERE id=?", (account_id,)
        ).fetchone()
        if account is None:
            raise ValueError("unknown-account")
        if account["sms_provider"] == "local":
            raise ValueError("crew-profile-has-no-dispatch")
        if kind == "action" and self._google_change_blocks(db, account_id, args.get("name")):
            from .contracts import ProviderError

            raise ProviderError("google-connection-changing")
        from .privacy import blocked

        if (parent and blocked(db, account_id, parent)) or (
            args.get("event_id") and blocked(db, account_id, args["event_id"])
        ):
            raise ValueError("content-erased")
        now = self.clock()
        task_id = identity(account_id, kind, key)
        if db.execute("SELECT 1 FROM tasks WHERE id=?", (task_id,)).fetchone():
            return task_id
        if parent and kind in ("action", "sms", "reminder", "briefing"):
            origin = db.execute(
                "SELECT COALESCE(approval_binding,json_extract(args,'$.messages_binding')) "
                "FROM tasks WHERE id=? AND account_id=?",
                (parent, account_id),
            ).fetchone()
            binding = origin[0] if origin else None
            if kind == "sms":
                binding = self.scheduled_message_binding(account_id, parent, _db=db) or binding
            if binding is not None:
                args = args | {"messages_binding": binding}
        due = now if due is None else due
        if kind == "sms":
            from .policy import contact_decision

            decision = contact_decision(
                json.loads(account["preferences"]), now, channel="sms", urgency=urgency, category=category
            )
            if not decision["allowed"]:
                due = max(due, decision["next_at"] or now + 300)
        expires = max(due, now) + 86400 if expires is None else expires
        if kind == "sms" and (proposal := review_action or parent):
            review = db.execute(
                "SELECT id,expires FROM tasks WHERE id=? AND account_id=? AND epoch=? "
                "AND kind='action' AND state='proposed'",
                (proposal, account_id, account["epoch"]),
            ).fetchone()
            if review_action is not None and review is None:
                raise ValueError("review-proposal-unavailable")
            if review:
                review_action = review["id"]
                expires = min(expires, review["expires"])
        parts = [args]
        if kind == "sms" and account["sms_provider"] == "bandwidth" and "messages_binding" not in args:
            body = args["body"]
            bodies = (
                bandwidth_sms_parts(body, literal_ascii=True)
                if literal_sms and review_action is None
                else bandwidth_sms_parts(body)
            )
            parts = [args | {"body": body} for body in bodies]
        previous = None
        for index, part in enumerate(parts):
            part_id = task_id if index == 0 else identity(account_id, kind, key, "part", index)
            db.execute(
                "INSERT OR IGNORE INTO tasks(id,account_id,kind,args,state,due,created,expires,epoch,"
                "parent,approved_until,action_digest,urgency,category,sms_previous,sms_review_action) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    part_id,
                    account_id,
                    kind,
                    encode(part),
                    state,
                    due,
                    now,
                    expires,
                    account["epoch"],
                    parent,
                    approved_until,
                    _action_digest(account_id, part_id, part) if kind == "action" else None,
                    urgency,
                    encode(category),
                    previous,
                    review_action,
                ),
            )
            previous = part_id
            from .presence import alias

            if kind == "conversation":
                alias(db, account_id, args["event_id"], part_id)
            elif kind == "sms" and parent:
                alias(db, account_id, parent, part_id)
        return task_id

    def _enqueue_reply(self, db, task, reply, key, *, metadata=None, expires=None, literal_sms=False):
        account_id = task["account_id"]
        literal_sms = literal_sms or (metadata is not None and "status_reply_digest" in metadata)
        provider = db.execute("SELECT sms_provider FROM accounts WHERE id=?", (account_id,)).fetchone()[0]
        native = (
            task.get("approval_binding") is not None
            or "messages_binding" in task["args"]
            or (
                task.get("kind") in {"reminder", "briefing"}
                and self.scheduled_message_binding(account_id, task["id"], _db=db) is not None
            )
        )
        parts = (
            [reply]
            if provider == "bandwidth" or native
            else [reply[i : i + 1400] for i in range(0, len(reply), 1400)]
        )
        for index, part in enumerate(parts):
            body = part if len(parts) == 1 else f"({index + 1}/{len(parts)}) " + part
            self._enqueue(
                db,
                account_id,
                "sms",
                {"body": body, **(metadata or {})},
                key + f":{index}",
                parent=task["id"],
                expires=expires,
                literal_sms=literal_sms,
            )

    def scheduled_message_binding(self, account_id, occurrence_id, *, _db=None):
        """Read the route of the action that created this local schedule."""
        with self.db() if _db is None else nullcontext(_db) as db:
            row = db.execute(
                "SELECT COALESCE(creator.approval_binding,json_extract(creator.args,'$.messages_binding')) "
                "FROM tasks occurrence "
                "JOIN schedules s ON s.id=occurrence.parent AND s.account_id=occurrence.account_id "
                "AND s.kind=occurrence.kind JOIN tasks creator ON creator.id=s.id "
                "AND creator.account_id=s.account_id AND creator.kind='action' "
                "WHERE occurrence.id=? AND occurrence.account_id=? AND occurrence.kind IN ('reminder','briefing')",
                (occurrence_id, account_id),
            ).fetchone()
            return row[0] if row else None

    def enqueue(self, account_id, kind, args, key, **kwargs):
        if kind == "action" and isinstance(args, dict) and args.get("name") in {"tasks.task.reschedule", "tasks.task.complete"}:
            raise ValueError("studio-reschedule-dedicated-review-required")
        if kind == "action" and isinstance(args, dict) and (args.get("name")=="calendar.cancel" or "calendar_cancel_source" in args):
            raise ValueError("calendar-cancellation-dedicated-review-required")
        if kind=="action" and isinstance(args,dict) and (args.get("name")=="briefing.prepare" or "briefing_now_source" in args):
            raise ValueError("briefing-now-dedicated-review-required")
        if kind == "action" and isinstance(args, dict) and "lead_send_source" in args:
            raise ValueError("lead-send-dedicated-review-required")
        if kind == "action" and isinstance(args, dict) and "draft_send_source" in args:
            raise ValueError("draft-send-dedicated-review-required")
        if kind == "action" and isinstance(args, dict) and "reminder_replace_source" in args:
            raise ValueError("reminder-replacement-dedicated-review-required")
        if kind=="action" and isinstance(args,dict) and "task_reminder_source" in args:
            raise ValueError("task-reminder-dedicated-review-required")
        if kind == "action" and isinstance(args, dict) and "task_calendar_source" in args:
            raise ValueError("task-calendar-dedicated-review-required")
        if kind == "action" and isinstance(args, dict) and "calendar_task_source" in args:
            raise ValueError("calendar-task-dedicated-review-required")
        if kind == "action" and isinstance(args, dict) and "gmail_calendar_source" in args:
            raise ValueError("gmail-calendar-dedicated-review-required")
        if kind == "action" and isinstance(args, dict) and "gmail_reminder_source" in args:
            raise ValueError("gmail-followup-reminder-dedicated-review-required")
        if kind == "action" and isinstance(args, dict) and "calendar_reminder_source" in args:
            raise ValueError("selected-calendar-reminder-dedicated-review-required")
        if kind == "action" and isinstance(args, dict) and "calendar_reschedule_source" in args:
            raise ValueError("selected-calendar-reschedule-dedicated-review-required")
        if kind == "action" and isinstance(args, dict) and "combined_day_plan" in args:
            raise ValueError("combined-day-plan-dedicated-review-required")
        if kind == "action" and isinstance(args, dict) and "gmail_reply_source" in args:
            raise ValueError("studio-gmail-reply-dedicated-review-required")
        if kind == "action" and isinstance(args, dict) and "calendar_offer" in args:
            raise ValueError("studio-calendar-offer-dedicated-review-required")
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            return self._enqueue(db, account_id, kind, args, key, **kwargs)

    def receive(
        self,
        account_id,
        event_id,
        text,
        *,
        messages_binding=None,
        source_current=None,
        source_owner=None,
        bandwidth_created_at=_NO_PROVIDER_TIME,
        rcs_sent_at=_NO_PROVIDER_TIME,
        imessage_sent_at=_NO_PROVIDER_TIME,
        telegram_sent_at=_NO_PROVIDER_TIME,
    ):
        """Only call after channel signature and exact account/sender/number validation."""
        from .company_controls import is_stop_text

        if not isinstance(text, str) or not text.strip() or len(text) > 1600 or "\x00" in text:
            return "refused"
        if telegram_sent_at is not _NO_PROVIDER_TIME:
            if (
                messages_binding is None
                or bandwidth_created_at is not _NO_PROVIDER_TIME
                or rcs_sent_at is not _NO_PROVIDER_TIME
                or imessage_sent_at is not _NO_PROVIDER_TIME
            ):
                return "refused"
            column, provider_time = "telegram_sent_at", telegram_sent_at
        elif imessage_sent_at is not _NO_PROVIDER_TIME:
            if (
                messages_binding is None
                or bandwidth_created_at is not _NO_PROVIDER_TIME
                or rcs_sent_at is not _NO_PROVIDER_TIME
            ):
                return "refused"
            column, provider_time = "imessage_sent_at", imessage_sent_at
        elif rcs_sent_at is not _NO_PROVIDER_TIME:
            if messages_binding is None or bandwidth_created_at is not _NO_PROVIDER_TIME:
                return "refused"
            column, provider_time = "rcs_sent_at", rcs_sent_at
        elif bandwidth_created_at is not _NO_PROVIDER_TIME:
            column, provider_time = "bandwidth_created_at", bandwidth_created_at
        else:
            column, provider_time = None, None
        now, digest = self.clock(), hashlib.sha256(text.encode()).hexdigest()
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            account = db.execute("SELECT * FROM accounts WHERE id=?", (account_id,)).fetchone()
            if (
                account is None
                or account["sms_provider"] == "local"
                or (column == "bandwidth_created_at" and account["sms_provider"] != "bandwidth")
                or (source_owner is not None and account["owner"] != source_owner)
                or (messages_binding is not None and not (source_current and source_current()))
            ):
                return "refused"
            old = db.execute(
                "SELECT digest FROM receipts WHERE account_id=? AND event_id=?", (account_id, event_id)
            ).fetchone()
            if old:
                return "duplicate" if hmac.compare_digest(old[0], digest) else "refused"
            db.execute(
                "INSERT INTO receipts(account_id,event_id,digest,created) VALUES(?,?,?,?)",
                (account_id, event_id, digest, now),
            )
            if text.strip().upper() in OPT_OUT_WORDS:
                from .company_controls import stop

                stop(db, account_id, source=event_id, now=now)
                db.execute(
                    "UPDATE accounts SET enabled=0,epoch=epoch+1,link_hash=NULL,link_until=NULL,"
                    "number_verify_hash=NULL,number_verify_until=NULL WHERE id=?",
                    (account_id,),
                )
                self.retire_invalid_read_connections(account_id, _db=db)
                db.execute(
                    "UPDATE tasks SET state='cancelled',error='owner-stop' WHERE account_id=? "
                    "AND state IN ('proposed','waiting','running') AND stage!='issuing'",
                    (account_id,),
                )
                return "opted-out"
            if column is not None:
                reason = None
                if not fresh_provider_time(provider_time, self.clock()):
                    reason = "missing-or-invalid-time" if provider_time is None else "outside-time-window"
                else:
                    last = db.execute(
                        f"SELECT MAX({column}) FROM receipts WHERE account_id=? AND {column} IS NOT NULL",
                        (account_id,),
                    ).fetchone()[0]
                    if last is not None and provider_time < last:
                        reason = "older-than-accepted-input"
                if reason:
                    reordered_stop = (
                        reason == "older-than-accepted-input"
                        and account["enabled"]
                        and account["provisioned"]
                        and is_stop_text(text)
                    )
                    activity = {
                        "bandwidth_created_at": "bandwidth-stale-input",
                        "rcs_sent_at": "rcs-stale-input",
                        "imessage_sent_at": "imessage-stale-input",
                        "telegram_sent_at": "telegram-stale-input",
                    }[column]
                    if reordered_stop:
                        activity = "company-stop-reordered"
                    db.execute(
                        "INSERT INTO activity(account_id,event,detail,created) VALUES(?,?,?,?)",
                        (
                            account_id,
                            activity,
                            encode({"source": event_id, "reason": reason}),
                            now,
                        ),
                    )
                    if not reordered_stop:
                        return "stale-inbound"
            if (
                messages_binding is None
                and account["sms_provider"] == "bandwidth"
                and text.startswith("VANCE VERIFY ")
            ):
                verification_time = self.clock()
                challenge = re.fullmatch(r"VANCE VERIFY ([0-9a-f]{32})", text)
                valid = (
                    challenge is not None
                    and not account["provisioned"]
                    and not account["enabled"]
                    and account["number_verify_hash"]
                    and account["number_verify_until"] is not None
                    and account["number_verify_until"] > verification_time
                    and hmac.compare_digest(
                        account["number_verify_hash"], hashlib.sha256(challenge[1].encode()).hexdigest()
                    )
                )
                if not valid:
                    return "number-verification-ignored"
                _record_provider_time(db, account_id, event_id, column, provider_time)
                db.execute(
                    "UPDATE accounts SET provisioned=1,enabled=1,number_verify_hash=NULL,number_verify_until=NULL,"
                    "link_hash=NULL,link_until=NULL WHERE id=?",
                    (account_id,),
                )
                self.retire_invalid_read_connections(account_id, _db=db)
                db.execute(
                    "INSERT INTO activity(account_id,event,detail,created) VALUES(?,'number-route-verified',?,?)",
                    (
                        account_id,
                        encode(
                            {
                                "provider": "bandwidth",
                                "method": "authenticated-owner-sms-challenge",
                                "receipt": event_id,
                            }
                        ),
                        verification_time,
                    ),
                )
                self._enqueue(
                    db,
                    account_id,
                    "sms",
                    {
                        "body": "I'm Vance, your assistant. Your phone is linked. "
                        "You can ask questions, request tasks, or text HELP. Timezone: " + account["timezone"]
                    },
                    event_id + ":welcome",
                )
                return "number-route-proved"
            if messages_binding is None and text.startswith("VANCE LINK "):
                valid = (
                    account["provisioned"]
                    and account["link_hash"]
                    and account["link_until"] > now
                    and hmac.compare_digest(
                        account["link_hash"], hashlib.sha256(text[11:].strip().encode()).hexdigest()
                    )
                )
                if not valid:
                    return "link-ignored"
                _record_provider_time(db, account_id, event_id, column, provider_time)
                db.execute(
                    "UPDATE accounts SET enabled=1,link_hash=NULL,link_until=NULL WHERE id=?", (account_id,)
                )
                self.retire_invalid_read_connections(account_id, _db=db)
                self._enqueue(
                    db,
                    account_id,
                    "sms",
                    {
                        "body": "I'm Vance, your assistant. Your phone is linked. "
                        "You can ask questions, request tasks, or text HELP. Timezone: " + account["timezone"]
                    },
                    event_id + ":welcome",
                )
                return "link-proved"
            if not account["enabled"]:
                return "disabled"
            from .revisions import out_of_order_text_correction, prepare as prepare_revision

            if provider_time is not None:
                from .presence import rejects_earlier_context_text

                sent_at = min(now, provider_time)
                if rejects_earlier_context_text(db, account, text, sent_at):
                    db.execute(
                        "INSERT INTO activity(account_id,event,detail,created) VALUES(?,?,?,?)",
                        (account_id, "company-context-stale-input", encode({"source": event_id}), now),
                    )
                    return "stale-inbound"
                if out_of_order_text_correction(db, account_id, text, sent_at):
                    db.execute(
                        "INSERT INTO activity(account_id,event,detail,created) VALUES(?,?,?,?)",
                        (account_id, "revision-stale-input", encode({"source": event_id}), now),
                    )
                    return "stale-inbound"
            _record_provider_time(db, account_id, event_id, column, provider_time)
            intake_zone, prior_message_id = self.intake_context(account_id, db)
            db.execute(
                "INSERT INTO messages(account_id,event_id,role,content,created,intake_timezone,prior_message_id) "
                "VALUES(?,?,'user',?,?,?,?)",
                (account_id, event_id, text, now, intake_zone, prior_message_id),
            )
            payload = {"event_id": event_id, "text": text}
            if messages_binding is not None:
                payload["messages_binding"] = messages_binding
            from .studio_calendar_offer import recognizes as calendar_offer_form
            from .calendar_offer_conversation import (
                recognizes as natural_calendar_offer,
                requires_clarification as natural_offer_clarification,
            )

            from .calendar_offer_conversation import answer_recognizes as calendar_offer_answer
            from .calendar_offer_text_continuity import answer_lane as text_offer_answer_lane

            natural_text_offer = (
                natural_calendar_offer(text)
                or natural_offer_clarification(text)
                or (
                    calendar_offer_answer(text)
                    and text_offer_answer_lane(
                        db,
                        account_id,
                        event_id,
                        now,
                        binding=messages_binding,
                        text=text,
                        require_fresh=False,
                    )
                )
            )
            if calendar_offer_form(text) or natural_text_offer:
                if natural_text_offer:
                    payload["calendar_offer_text_turn"] = True
                # The literal Studio-only form is inert on text transports.
                # It must not bind a correction or contact/preference update.
                from .presence import bind_turn

                bind_turn(
                    self, db, account_id, event_id, text, channel="sms", messages_binding=messages_binding
                )
                self._enqueue(db, account_id, "conversation", payload, event_id)
                return "accepted"
            revision_id = prepare_revision(
                self, db, account_id, event_id, text, messages_binding=messages_binding
            )
            if revision_id:
                payload["revision_id"] = revision_id
            else:
                from .contacts import capture_answer

                payload.update(capture_answer(db, account, event_id, text, messages_binding, now))
            from .work_status import (
                capture_followup,
                capture_home_recheck,
                capture_recheck,
                explicit_task_id,
                home_recheck_id,
                is_followup,
                is_recheck_followup,
                recheck_task_id,
            )

            status_target = explicit_task_id(text)
            if status_target is not None:
                payload["status_target"] = status_target
            elif is_followup(text):
                payload.update(
                    capture_followup(
                        self, db, account, event_id, provider_time=provider_time, binding=messages_binding
                    )
                )
            elif is_recheck_followup(text):
                payload.update(
                    capture_recheck(
                        self,
                        db,
                        account,
                        event_id,
                        channel="sms",
                        provider_time=provider_time,
                        binding=messages_binding,
                    )
                )
            elif (recheck_id := recheck_task_id(text)) is not None:
                payload["recheck_target"] = recheck_id
            elif (draft_id := home_recheck_id(text)) is not None:
                payload.update(capture_home_recheck(db, account, event_id, draft_id, provider_time))
            payload.update(self._text_contact_update(db, account, event_id, text, now, provider_time))
            cancel = re.fullmatch(r"(?i)cancel\s+([a-f0-9]{32})", text.strip())
            if cancel:
                payload["cancel_result"] = self._cancel(db, account_id, cancel[1])
            self._enqueue(db, account_id, "conversation", payload, event_id)
        return "accepted"

    def _text_contact_update(self, db, account, event_id, text, now, provider_time):
        from .policy import merge_contact_update, parse_contact_request, tightens_temporary_pause

        sent_at = min(now, provider_time) if provider_time is not None else now
        timezone = account["timezone"]
        update = parse_contact_request(text, sent_at, timezone)
        if update is None:
            return {}
        prefs = json.loads(account["preferences"])
        detail = {"source": event_id}
        try:
            if provider_time is not None and ("quiet_start" in update or "quiet_end" in update):
                from .studio_quiet_hours import superseded_signed_edit

                if superseded_signed_edit(db, account["id"], sent_at):
                    return {"preference_update_ignored": "superseded"}
            if "temporary_restriction" in update:
                rule = update["temporary_restriction"]
                if rule and rule["until"] <= now:
                    return {"preference_update_ignored": "expired"}
                channels = rule["channels"] if rule else ["sms", "voice"]
                detail["contact_channels"] = channels
                if provider_time is not None:
                    latest = db.execute(
                        "SELECT MAX(MIN(a.created,COALESCE(r.bandwidth_created_at,r.rcs_sent_at,r.imessage_sent_at,r.telegram_sent_at,a.created))) "
                        "FROM activity a LEFT JOIN receipts r ON r.account_id=a.account_id "
                        "AND r.event_id=json_extract(a.detail,'$.source') "
                        "WHERE a.account_id=? AND a.event='preferences-updated' AND a.created>=? AND ("
                        "json_type(a.detail,'$.update.timezone') IS NOT NULL OR "
                        "(json_type(a.detail,'$.update.temporary_restriction') IS NOT NULL AND "
                        "(json_type(a.detail,'$.contact_channels') IS NULL OR "
                        "EXISTS(SELECT 1 FROM json_each(a.detail,'$.contact_channels') c "
                        "WHERE c.value IN (SELECT value FROM json_each(?))))))",
                        (account["id"], sent_at, encode(channels)),
                    ).fetchone()[0]
                    if latest is not None and (
                        latest > sent_at
                        or latest == sent_at
                        and not tightens_temporary_pause(prefs, update, now)
                    ):
                        return {"preference_update_ignored": "superseded"}
            merged = merge_contact_update(prefs, update, now)
        except (ValueError, TypeError, OverflowError, OSError):
            return {"preference_update_refused": True}
        prefs.update(merged)
        detail["update"] = merged
        db.execute("UPDATE accounts SET preferences=? WHERE id=?", (encode(prefs), account["id"]))
        db.execute(
            "INSERT INTO activity(account_id,event,detail,created) VALUES(?,'preferences-updated',?,?)",
            (account["id"], encode(detail), now),
        )
        return {"preference_update": update, "preference_timezone": timezone}

    def history(
        self,
        account_id,
        limit=24,
        *,
        event_id=None,
        for_reasoning=False,
        lane_scope=None,
        allow_lane_recall=True,
    ):
        """Project reviews, status and style previews for the model without changing the transcript."""
        from .work_status import is_overview
        from .gmail_calendar_event import recognizes as gmail_calendar_request, exact_details as gmail_calendar_details
        from .gmail_followup_reminder import recognizes as gmail_reminder_request
        from .studio_calendar_cancel import recognizes as selected_cancel, recognizes_recheck as cancel_check

        def chat_literal(content):
            if "google chat" not in content.casefold():
                return False
            from .google_chat_plan import exact_arguments

            return exact_arguments(content, "chat.space.get") is not None

        def teams_literal(content):
            if "microsoft teams" not in content.casefold():
                return False
            from .microsoft_teams_plan import exact_arguments

            return exact_arguments(content, "microsoft-teams.channel.get") is not None

        def airtable_literal(content):
            if "airtable" not in content.casefold():
                return False
            from .airtable_plan import exact_arguments

            return exact_arguments(content, "airtable.records.list") is not None

        def todoist_literal(content):
            if "todoist" not in content.casefold():
                return False
            from .todoist_plan import exact_arguments

            return exact_arguments(content, "todoist.tasks.list") is not None

        def figma_literal(content):
            if "figma" not in content.casefold():
                return False
            from .figma_plan import exact_arguments

            return exact_arguments(content, "figma.file.get") is not None

        def mastodon_literal(content):
            if "mastodon" not in content.casefold():
                return False
            from .mastodon_plan import exact_arguments
            return exact_arguments(content, "mastodon.list.get") is not None

        def vimeo_literal(content):
            if "vimeo" not in content.casefold():
                return False
            from .vimeo_plan import exact_arguments
            return exact_arguments(content, "vimeo.video.get") is not None

        def smartsheet_literal(content):
            if "smartsheet" not in content.casefold():
                return False
            from .smartsheet_plan import exact_arguments
            return exact_arguments(content, "smartsheet.cell.get") is not None

        def zotero_literal(content):
            if "zotero" not in content.casefold():
                return False
            from .zotero_plan import exact_arguments
            return exact_arguments(content, "zotero.item.get") is not None

        def wrike_literal(content):
            if "wrike" not in content.casefold():
                return False
            from .wrike_plan import exact_arguments
            return exact_arguments(content, "wrike.schedule.get") is not None

        def microsoft_lists_literal(content):
            if "microsoft lists" not in content.casefold():
                return False
            from .microsoft_lists_plan import exact_arguments
            return any(exact_arguments(content, op) is not None for op in ("microsoft-lists.list.get", "microsoft-lists.item.get"))

        def sentry_literal(content):
            if "sentry" not in content.casefold():
                return False
            from .sentry_plan import exact_arguments
            return any(exact_arguments(content, op) is not None for op in ("sentry.organization.get", "sentry.error_count.get"))

        def shifts_literal(content):
            if "shifts" not in content.casefold():
                return False
            from .microsoft_shifts_plan import exact_arguments
            return exact_arguments(content, "shifts.shift.get") is not None

        def planner_literal(content):
            if "planner" not in content.casefold():
                return False
            from .microsoft_planner_plan import exact_arguments
            return exact_arguments(content, "planner.plan.get") is not None

        def youtube_literal(content):
            if "youtube" not in content.casefold():
                return False
            from .youtube_plan import exact_arguments
            return exact_arguments(content, "youtube.video.get") is not None

        def search_console_literal(content):
            if "search console" not in content.casefold():
                return False
            from .google_search_console_plan import exact_arguments
            return any(exact_arguments(content, op) is not None for op in ("search-console.property.get", "search-console.performance.get"))

        def analytics_literal(content):
            if "analytics" not in content.casefold():
                return False
            from .google_analytics_plan import exact_arguments

            return any(exact_arguments(content, operation) is not None for operation in ("analytics.property.get", "analytics.active_users.get"))

        def confluence_literal(content):
            if "confluence" not in content.casefold():
                return False
            from .confluence_plan import exact_arguments

            return exact_arguments(content, "confluence.page.get") is not None

        def box_literal(content):
            if "box" not in content.casefold():
                return False
            from .box_plan import exact_arguments

            return exact_arguments(content, "box.file.get") is not None

        def monday_literal(content):
            if "monday.com" not in content.casefold():
                return False
            from .monday_plan import exact_arguments

            return exact_arguments(content, "monday.board.get") is not None

        def miro_literal(content):
            if "miro" not in content.casefold():
                return False
            from .miro_plan import exact_arguments

            return exact_arguments(content, "miro.board.get") is not None

        def calendly_literal(content):
            if "calendly" not in content.casefold():
                return False
            from .calendly_plan import exact_arguments

            return exact_arguments(content, "calendly.event_type.get") is not None

        def jira_literal(content):
            if "jira" not in content.casefold():
                return False
            from .jira_plan import exact_arguments

            return exact_arguments(content, "jira.issue.get") is not None

        def hubspot_literal(content):
            if "hubspot" not in content.casefold():
                return False
            from .hubspot_plan import exact_arguments

            return exact_arguments(content, "hubspot.company.get") is not None

        def zoom_literal(content):
            if "zoom" not in content.casefold():
                return False
            from .zoom_plan import exact_arguments

            return exact_arguments(content, "zoom.meetings.list") is not None

        def outlook_contact_literal(content):
            if "outlook contact" not in content.casefold():
                return False
            from .outlook_contacts_plan import exact_arguments

            return exact_arguments(content, "outlook-contacts.contact.get") is not None

        with self.read_db() as db:
            current = (
                db.execute(
                    "SELECT m.id,m.role,m.content,m.created,m.prior_message_id,c.context FROM messages m LEFT JOIN company_turns c "
                    "ON c.account_id=m.account_id AND c.event_id=m.event_id "
                    "WHERE m.account_id=? AND m.event_id=? AND m.role='user' "
                    "AND NOT EXISTS(SELECT 1 FROM privacy_items p WHERE p.account_id=m.account_id AND p.item_id=m.event_id)",
                    (account_id, event_id),
                ).fetchone()
                if event_id
                else None
            )
            from .studio_conversation_lanes import history_clause
            from .reply_guard import _is_work_request, _normalized_text

            focus_clause, focus_parameters = history_clause(
                db,
                account_id,
                event_id,
                for_reasoning=for_reasoning,
                normal=not bool(current and current["context"]),
                allow_lane_recall=bool(
                    allow_lane_recall
                    and current
                    and not _is_work_request(_normalized_text(current["content"]))
                ),
            )
            rows = db.execute(
                "SELECT m.role,CASE WHEN ? AND m.role='assistant' AND (m.journal_reply=1 "
                # Older voice turns lack a marker. The saved-receipt formatter used
                # this prefix, and playback might have stopped within the receipt.
                "OR m.content GLOB 'Last saved result:*' OR EXISTS("
                "SELECT 1 FROM tasks t WHERE t.id=m.event_id AND t.account_id=m.account_id AND ("
                "t.kind IN ('action','briefing') OR (t.kind='conversation' AND json_valid(t.result) "
                "AND (json_type(t.result,'$.presentation.work_status')='object' "
                "OR json_type(t.result,'$.presentation.calendar_refresh_job')='text'))))) "
                "THEN CASE WHEN c.event_id IS NOT NULL THEN ? ELSE ? END ELSE m.content END AS content,m.created,m.event_id,"
                "CASE WHEN ? AND m.role='assistant' THEN COALESCE("
                "(SELECT source.content FROM messages source WHERE source.account_id=m.account_id "
                "AND source.event_id=m.event_id AND source.role='user'),"
                "(SELECT json_extract(t.args,'$.text') FROM tasks t WHERE t.account_id=m.account_id "
                "AND t.id=m.event_id AND t.kind='conversation' AND json_valid(t.args))) END AS source_text,"
                "CASE WHEN ? AND m.role='assistant' THEN (SELECT json_extract(t.result,'$.action') "
                "FROM tasks t WHERE t.account_id=m.account_id AND t.id=m.event_id AND t.kind='conversation' "
                "AND t.state='verified' AND json_valid(t.result) "
                "AND json_extract(t.result,'$.reply')=m.content) END AS review_action "
                "FROM messages m LEFT JOIN company_turns c "
                "ON c.account_id=m.account_id AND c.event_id=m.event_id WHERE m.account_id=? "
                "AND COALESCE(c.context,'')=? AND NOT EXISTS(SELECT 1 FROM company_recall_exclusions x "
                "WHERE x.account_id=m.account_id AND x.event_id=m.event_id) "
                "AND NOT EXISTS(SELECT 1 FROM privacy_items p WHERE p.account_id=m.account_id AND p.item_id=m.event_id) "
                f"{focus_clause}"
                "AND (m.id<? OR (?='' AND m.role!='user')) "
                "AND (? IS NULL OR m.id<=? OR (m.role='assistant' AND EXISTS("
                "SELECT 1 FROM messages source WHERE source.account_id=m.account_id "
                "AND source.role='user' AND source.id<=? AND (source.event_id=m.event_id OR EXISTS("
                "SELECT 1 FROM tasks reply_task WHERE reply_task.account_id=m.account_id AND reply_task.id=m.event_id "
                "AND reply_task.kind='conversation' AND json_extract(reply_task.args,'$.event_id')=source.event_id) OR EXISTS("
                "SELECT 1 FROM owner_action_links l WHERE l.account_id=m.account_id AND l.action_id=m.event_id "
                "AND l.event_id=source.event_id))))) ORDER BY m.id DESC LIMIT ?",
                (
                    for_reasoning,
                    HOME_STATUS_REFERENCE,
                    JOURNAL_REFERENCE,
                    for_reasoning,
                    for_reasoning,
                    account_id,
                    (current["context"] or "") if current else "",
                    *focus_parameters,
                    current["id"] if current else 2**63 - 1,
                    (current["context"] or "") if current else "",
                    current["prior_message_id"] if current else None,
                    current["prior_message_id"] if current else None,
                    current["prior_message_id"] if current else None,
                    min(limit, 100),
                ),
            ).fetchall()
            if current and current["context"]:
                from .company_controls import settings_db

                if settings_db(db, account_id, current["context"])["recall"] != "on":
                    rows = []
            else:
                from .presence import private_revision_turn, unbound_private_action

                rows = [
                    row
                    for row in rows
                    if not private_revision_turn(db, account_id, row["event_id"])
                    and not unbound_private_action(db, account_id, row["event_id"])
                ]
            if lane_scope is not None:
                from .studio_conversation_focus import event_serial

                # Attribute the actual returned context, not the presence of a
                # saved lane somewhere in the database. Any cross-focus input
                # is conversational only, never authority for a new action.
                lane_scope["cross_focus"] = bool(
                    len(focus_parameters) == 6
                    and any(
                        event_serial(db, account_id, source) != focus_parameters[0]
                        for source in {row["event_id"] for row in rows}
                    )
                )
            retired_draft_sources = set()
            if for_reasoning and db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='studio_mail_drafts'").fetchone():
                candidate_events = {row["event_id"] for row in rows} | ({event_id} if event_id else set())
                if candidate_events:
                    placeholders = ",".join("?" for _ in candidate_events)
                    retired_draft_sources.update(
                        row[0] for row in db.execute(
                            f"SELECT source_event_id FROM studio_mail_drafts WHERE account_id=? AND source_event_id IN ({placeholders})",
                            (account_id, *candidate_events),
                        )
                    )
        history = []
        for row in reversed(rows):
            content = row["content"]
            if for_reasoning and row["event_id"] in retired_draft_sources:
                content = "Earlier owner email proposal was saved as a local draft; open Email drafts for exact current content."
            elif (
                for_reasoning
                and current
                and current["context"]
                and row["role"] == "user"
                and content.lstrip().upper().startswith("HOME QUEUE ")
            ):
                content = HOME_DRAFT_REFERENCE
            elif (
                for_reasoning
                and row["role"] == "user"
                and content.startswith(("Create Google task from exact form ","Create Google task for selected Calendar event from exact form "))
            ):
                # Literal titles and protected list IDs are reviewed data, not
                # model instructions or reusable connection context.
                content = "I asked Vance to review an exact Google task in Studio."
            elif for_reasoning and row["role"] == "user" and content.startswith("Prepare exact lead follow-up review "):
                content = "I asked Vance to prepare an exact lead follow-up review in Studio."
            elif for_reasoning and row["role"] == "user" and content.startswith("Review saved local email draft from exact form "):
                content = "I asked Vance to review a saved local email draft."
            elif for_reasoning and row["role"] == "user" and content.startswith("Replace scheduled local reminder from exact form "):
                content = "I asked Vance to review an exact replacement local reminder in Studio."
            elif for_reasoning and row["role"]=="user" and content.startswith("Create local reminder for selected Google task from exact form "):
                content="I asked Vance to review a local reminder for an exact selected Google task in Studio."
            elif for_reasoning and row["role"] == "user" and content.startswith("Create Calendar event for selected Google task from exact form "):
                content = "I asked Vance to review an exact Calendar event from a selected Google task in Studio."
            elif for_reasoning and row["role"] == "user" and (selected_cancel(content) or cancel_check(content)):
                content = "I asked Vance to review or check an exact Calendar event cancellation in Studio."
            elif for_reasoning and row["role"] == "user" and (gmail_calendar_request(content) or gmail_calendar_details(content)):
                content = "I asked Vance to review an exact personal Calendar event from a Gmail message in Studio."
            elif for_reasoning and row["role"] == "user" and gmail_reminder_request(content):
                content = "I asked Vance for an exact Gmail follow-up reminder in Studio."
            elif (
                for_reasoning
                and row["role"] == "user"
                and content.startswith("Create local reminder for selected Calendar event from exact form ")
            ):
                content = "I asked Vance to review a local reminder for an exact selected Calendar event in Studio."
            elif (
                for_reasoning
                and row["role"] == "user"
                and content.startswith("Create Google calendar event from exact form ")
            ):
                content = "I asked Vance to review an exact Calendar event in Studio."
            elif (
                for_reasoning and row["role"] == "user" and content.startswith("Create Microsoft To Do task ")
            ):
                content = "I asked Vance to review an exact Microsoft To Do task in Studio."
            elif for_reasoning and row["role"] == "user" and chat_literal(content):
                content = "I asked Vance to review exact Google Chat space metadata in Studio."
            elif for_reasoning and row["role"] == "user" and airtable_literal(content):
                content = "I asked Vance to review an exact selected Airtable record page in Studio."
            elif for_reasoning and row["role"] == "user" and todoist_literal(content):
                content = "I asked Vance to review an exact private Todoist project task page in Studio."
            elif for_reasoning and row["role"] == "user" and figma_literal(content):
                content = "I asked Vance to review exact Figma file metadata in Studio."
            elif for_reasoning and row["role"] == "user" and mastodon_literal(content):
                content = "I asked Vance to review exact Mastodon list metadata in Studio."
            elif for_reasoning and row["role"] == "user" and vimeo_literal(content):
                content = "I asked Vance to review exact Vimeo video metadata in Studio."
            elif for_reasoning and row["role"] == "user" and smartsheet_literal(content):
                content = "I asked Vance to review an exact Smartsheet cell in Studio."
            elif for_reasoning and row["role"] == "user" and zotero_literal(content):
                content = "I asked Vance to review an exact Zotero bibliography record in Studio."
            elif for_reasoning and row["role"] == "user" and wrike_literal(content):
                content = "I asked Vance to review an exact Wrike base work schedule in Studio."
            elif for_reasoning and row["role"] == "user" and microsoft_lists_literal(content):
                content = "I asked Vance to review an exact Microsoft Lists read in Studio."
            elif for_reasoning and row["role"] == "user" and sentry_literal(content):
                content = "I asked Vance to review an exact Sentry organization read in Studio."
            elif for_reasoning and row["role"] == "user" and shifts_literal(content):
                content = "I asked Vance to review exact Microsoft Shifts shared shift times in Studio."
            elif for_reasoning and row["role"] == "user" and planner_literal(content):
                content = "I asked Vance to review exact Microsoft Planner plan metadata in Studio."
            elif for_reasoning and row["role"] == "user" and youtube_literal(content):
                content = "I asked Vance to review exact YouTube video metadata in Studio."
            elif for_reasoning and row["role"] == "user" and search_console_literal(content):
                content = "I asked Vance to review an exact Search Console property read in Studio."
            elif for_reasoning and row["role"] == "user" and analytics_literal(content):
                content = "I asked Vance to review an exact Google Analytics property read in Studio."
            elif for_reasoning and row["role"] == "user" and confluence_literal(content):
                content = "I asked Vance to review exact Confluence page metadata in Studio."
            elif for_reasoning and row["role"] == "user" and box_literal(content):
                content = "I asked Vance to review exact Box file metadata in Studio."
            elif for_reasoning and row["role"] == "user" and monday_literal(content):
                content = "I asked Vance to review exact monday.com board metadata in Studio."
            elif for_reasoning and row["role"] == "user" and miro_literal(content):
                content = "I asked Vance to review exact Miro board metadata in Studio."
            elif for_reasoning and row["role"] == "user" and calendly_literal(content):
                content = "I asked Vance to review exact Calendly event type metadata in Studio."
            elif for_reasoning and row["role"] == "user" and jira_literal(content):
                content = "I asked Vance to review exact Jira issue metadata in Studio."
            elif for_reasoning and row["role"] == "user" and hubspot_literal(content):
                content = "I asked Vance to review exact HubSpot company metadata in Studio."
            elif for_reasoning and row["role"] == "user" and zoom_literal(content):
                content = "I asked Vance to review my hosted Zoom meeting metadata in Studio."
            elif for_reasoning and row["role"] == "user" and teams_literal(content):
                content = "I asked Vance to review exact Microsoft Teams channel metadata in Studio."
            elif for_reasoning and row["role"] == "user" and outlook_contact_literal(content):
                content = "I asked Vance to review an exact Outlook contact metadata read in Studio."
            elif for_reasoning and row["role"] == "assistant" and is_overview(row["source_text"]):
                content = HOME_STATUS_REFERENCE if current and current["context"] else JOURNAL_REFERENCE
            elif is_style_preview_reply(row["source_text"], content):
                content = STYLE_PREVIEW_REFERENCE
            elif (
                for_reasoning
                and row["role"] == "user"
                and (command := EXACT_REVIEW_COMMAND.fullmatch(content.strip()))
            ):
                content = f"I asked Vance to {command[1].lower()} a reviewed action."
            elif for_reasoning and isinstance(row["review_action"], str):
                # Drop only the footer this exact saved review actually carried.
                content = content.removesuffix(_review_footer(row["review_action"]))
            history.append({"role": row["role"], "content": content, "created": row["created"]})
        if current:
            entry = {k: current[k] for k in ("role", "content", "created")}
            if for_reasoning and event_id in retired_draft_sources:
                entry["content"] = "Earlier owner email proposal was saved as a local draft; open Email drafts for exact current content."
            elif for_reasoning and (selected_cancel(current["content"]) or cancel_check(current["content"])):
                entry["content"] = "I asked Vance to review or check an exact Calendar event cancellation in Studio."
            elif for_reasoning and (gmail_calendar_request(current["content"]) or gmail_calendar_details(current["content"])):
                entry["content"] = "I asked Vance to review an exact personal Calendar event from a Gmail message in Studio."
            elif for_reasoning and gmail_reminder_request(current["content"]):
                entry["content"] = "I asked Vance for an exact Gmail follow-up reminder in Studio."
            elif for_reasoning and current["content"].startswith(
                "Create local reminder for selected Calendar event from exact form "
            ):
                entry["content"] = "I asked Vance to review a local reminder for an exact selected Calendar event in Studio."
            elif for_reasoning and current["content"].startswith(
                "Create Google calendar event from exact form "
            ):
                entry["content"] = "I asked Vance to review an exact Calendar event in Studio."
            elif for_reasoning and current["content"].startswith("Review saved local email draft from exact form "):
                entry["content"] = "I asked Vance to review a saved local email draft."
            elif for_reasoning and current["content"].startswith("Replace scheduled local reminder from exact form "):
                entry["content"] = "I asked Vance to review an exact replacement local reminder in Studio."
            elif for_reasoning and current["content"].startswith("Create local reminder for selected Google task from exact form "):
                entry["content"]="I asked Vance to review a local reminder for an exact selected Google task in Studio."
            elif for_reasoning and current["content"].startswith("Create Calendar event for selected Google task from exact form "):
                entry["content"] = "I asked Vance to review an exact Calendar event from a selected Google task in Studio."
            elif for_reasoning and current["content"].startswith("Create Google task for selected Calendar event from exact form "):
                entry["content"] = "I asked Vance to review an exact Google task in Studio."
            elif for_reasoning and current["content"].startswith("Create Microsoft To Do task "):
                entry["content"] = "I asked Vance to review an exact Microsoft To Do task in Studio."
            elif for_reasoning and chat_literal(current["content"]):
                entry["content"] = "I asked Vance to review exact Google Chat space metadata in Studio."
            elif for_reasoning and airtable_literal(current["content"]):
                entry["content"] = "I asked Vance to review an exact selected Airtable record page in Studio."
            elif for_reasoning and todoist_literal(current["content"]):
                entry["content"] = (
                    "I asked Vance to review an exact private Todoist project task page in Studio."
                )
            elif for_reasoning and figma_literal(current["content"]):
                entry["content"] = "I asked Vance to review exact Figma file metadata in Studio."
            elif for_reasoning and mastodon_literal(current["content"]):
                entry["content"] = "I asked Vance to review exact Mastodon list metadata in Studio."
            elif for_reasoning and vimeo_literal(current["content"]):
                entry["content"] = "I asked Vance to review exact Vimeo video metadata in Studio."
            elif for_reasoning and smartsheet_literal(current["content"]):
                entry["content"] = "I asked Vance to review an exact Smartsheet cell in Studio."
            elif for_reasoning and zotero_literal(current["content"]):
                entry["content"] = "I asked Vance to review an exact Zotero bibliography record in Studio."
            elif for_reasoning and wrike_literal(current["content"]):
                entry["content"] = "I asked Vance to review an exact Wrike base work schedule in Studio."
            elif for_reasoning and microsoft_lists_literal(current["content"]):
                entry["content"] = "I asked Vance to review an exact Microsoft Lists read in Studio."
            elif for_reasoning and sentry_literal(current["content"]):
                entry["content"] = "I asked Vance to review an exact Sentry organization read in Studio."
            elif for_reasoning and shifts_literal(current["content"]):
                entry["content"] = "I asked Vance to review exact Microsoft Shifts shared shift times in Studio."
            elif for_reasoning and planner_literal(current["content"]):
                entry["content"] = "I asked Vance to review exact Microsoft Planner plan metadata in Studio."
            elif for_reasoning and youtube_literal(current["content"]):
                entry["content"] = "I asked Vance to review exact YouTube video metadata in Studio."
            elif for_reasoning and search_console_literal(current["content"]):
                entry["content"] = "I asked Vance to review an exact Search Console property read in Studio."
            elif for_reasoning and analytics_literal(current["content"]):
                entry["content"] = "I asked Vance to review an exact Google Analytics property read in Studio."
            elif for_reasoning and confluence_literal(current["content"]):
                entry["content"] = "I asked Vance to review exact Confluence page metadata in Studio."
            elif for_reasoning and box_literal(current["content"]):
                entry["content"] = "I asked Vance to review exact Box file metadata in Studio."
            elif for_reasoning and monday_literal(current["content"]):
                entry["content"] = "I asked Vance to review exact monday.com board metadata in Studio."
            elif for_reasoning and miro_literal(current["content"]):
                entry["content"] = "I asked Vance to review exact Miro board metadata in Studio."
            elif for_reasoning and calendly_literal(current["content"]):
                entry["content"] = "I asked Vance to review exact Calendly event type metadata in Studio."
            elif for_reasoning and jira_literal(current["content"]):
                entry["content"] = "I asked Vance to review exact Jira issue metadata in Studio."
            elif for_reasoning and hubspot_literal(current["content"]):
                entry["content"] = "I asked Vance to review exact HubSpot company metadata in Studio."
            elif for_reasoning and zoom_literal(current["content"]):
                entry["content"] = "I asked Vance to review my hosted Zoom meeting metadata in Studio."
            elif for_reasoning and teams_literal(current["content"]):
                entry["content"] = "I asked Vance to review exact Microsoft Teams channel metadata in Studio."
            elif for_reasoning and outlook_contact_literal(current["content"]):
                entry["content"] = "I asked Vance to review an exact Outlook contact metadata read in Studio."
            history.append(entry)
        return history[-limit:]

    def remember(self, account_id, name, content, source, *, _db=None, owner_explicit=False):
        if not 1 <= len(name) <= 80 or not 1 <= len(content) <= 2000:
            raise ValueError("memory-bounds")
        with self.db() if _db is None else nullcontext(_db) as db:
            if _db is None:
                db.execute("BEGIN IMMEDIATE")
            elif not db.in_transaction:
                raise ValueError("memory-transaction-required")
            from .privacy import blocked

            if blocked(db, account_id, source):
                raise ValueError("content-erased")
            db.execute(
                "INSERT INTO memories VALUES(?,?,?,?,?) ON CONFLICT(account_id,name) DO UPDATE SET "
                "content=excluded.content,source=excluded.source,updated=excluded.updated",
                (account_id, name, content, source, self.clock()),
            )
            if owner_explicit is True:
                db.execute(
                    "INSERT OR REPLACE INTO explicit_owner_memories VALUES(?,?,?)",
                    (
                        account_id,
                        name,
                        hashlib.sha256(encode([account_id, name, content, source]).encode()).hexdigest(),
                    ),
                )
            else:
                db.execute(
                    "DELETE FROM explicit_owner_memories WHERE account_id=? AND name=?", (account_id, name)
                )

    def forget(self, account_id, name, *, _db=None):
        with self.db() if _db is None else nullcontext(_db) as db:
            if _db is not None and not db.in_transaction:
                raise ValueError("memory-transaction-required")
            from .calendar_plan import clear_handoff_questions

            db.execute("PRAGMA secure_delete=ON")
            db.execute("DELETE FROM memories WHERE account_id=? AND name=?", (account_id, name))
            clear_handoff_questions(db, account_id)
            # Remove copies from context; backups still need their retention policy.
            db.execute("DELETE FROM messages WHERE account_id=?", (account_id,))
            db.execute("DELETE FROM owner_action_links WHERE account_id=?", (account_id,))
            db.execute("DELETE FROM revision_focus WHERE account_id=?", (account_id,))
            db.execute(
                "UPDATE action_revisions SET state='context-cleared' WHERE account_id=? "
                "AND state NOT IN ('replacement-proposed','selected')",
                (account_id,),
            )
            db.execute(
                "UPDATE tasks SET state='cancelled',error='revision-context-cleared' "
                "WHERE account_id=? AND kind='revision_reconcile' AND state IN ('waiting','running')",
                (account_id,),
            )
            if db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='local_voice_sessions'"
            ).fetchone():
                db.execute("UPDATE local_voice_sessions SET expires=0 WHERE account_id=?", (account_id,))
                db.execute("UPDATE local_voice_turns SET reply=NULL WHERE account_id=?", (account_id,))
            # Voice reasoning can run concurrently with the serialized SMS worker.
            # Expire those sessions so a pre-deletion response cannot be spoken.
            if expire_carrier_sessions(db, account_id):
                db.execute("UPDATE voice_bridge_turns SET reply=NULL WHERE account_id=?", (account_id,))

    def memories(self, account_id):
        with self.db() as db:
            return [
                dict(r)
                for r in db.execute(
                    "SELECT name,content,source,updated FROM memories "
                    "WHERE account_id=? ORDER BY updated DESC LIMIT 50",
                    (account_id,),
                )
            ]

    def set_preferences(
        self,
        account_id,
        update=None,
        *,
        source="local-owner-management",
        expected_epoch=None,
        command=None,
        channel="sms",
        merge_contact=False,
    ):
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT preferences,epoch,enabled FROM accounts WHERE id=?", (account_id,)
            ).fetchone()
            if row is None or (
                expected_epoch is not None and (row["epoch"] != expected_epoch or not row["enabled"])
            ):
                raise ValueError("preference-request-expired")
            prefs = json.loads(row["preferences"])
            from .profiles import parse_preference_command, update_preferences

            presentation = None
            if command is not None:
                # Reapply the explicit edit to the current row so independent
                # voice settings from another channel survive the update.
                presentation = parse_preference_command(command, prefs, channel=channel)
                if presentation is None or presentation["kind"] != "update":
                    return presentation
                update = {"communication": presentation["preferences"]["communication"]}
            if merge_contact:
                from .policy import merge_contact_update

                update = merge_contact_update(prefs, update, self.clock())
            prefs = update_preferences(prefs, update)
            ZoneInfo(prefs["timezone"])
            db.execute(
                "UPDATE accounts SET preferences=?,timezone=? WHERE id=?",
                (encode(prefs), prefs["timezone"], account_id),
            )
            db.execute(
                "INSERT INTO activity(account_id,event,detail,created) VALUES(?,'preferences-updated',?,?)",
                (account_id, encode({"source": source, "update": update}), self.clock()),
            )
            return presentation

    def grant(self, account_id, capability, constraints, expires):
        if type(constraints) is not dict:
            raise ValueError("grant-constraints-must-be-an-object")
        if expires <= self.clock():
            raise ValueError("expired-grant")
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            profile = db.execute("SELECT sms_provider FROM accounts WHERE id=?", (account_id,)).fetchone()
            if profile and profile[0] == "local":
                raise ValueError("crew-profile-has-no-dispatch")
            if self._google_change_blocks(db, account_id, capability):
                raise ValueError("google-connection-changing")
            db.execute(
                "INSERT OR REPLACE INTO grants VALUES(?,?,?,?)",
                (account_id, capability, encode(constraints), expires),
            )

    def google_connection_change(self, account_id, *, _db=None):
        with self.db() if _db is None else nullcontext(_db) as db:
            row = db.execute(
                "SELECT publication_id FROM google_connection_changes WHERE account_id=?", (account_id,)
            ).fetchone()
            return row[0] if row else None

    def begin_google_connection_change(self, account_id, publication_id):
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            pending = self.google_connection_change(account_id, _db=db)
            db.execute(
                "INSERT OR REPLACE INTO google_connection_changes VALUES(?,?)", (account_id, publication_id)
            )
            if pending is None:
                self.revoke(account_id, "google", _db=db)

    def finish_google_connection_change(self, account_id, publication_id):
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            return bool(
                db.execute(
                    "DELETE FROM google_connection_changes WHERE account_id=? AND publication_id=?",
                    (account_id, publication_id),
                ).rowcount
            )

    def _google_change_blocks(self, db, account_id, name):
        return (
            isinstance(name, str)
            and name.startswith(("gmail.", "calendar."))
            and self.google_connection_change(account_id, _db=db) is not None
        )

    def revoke(self, account_id, capability, *, provider_revision=None, _db=None):
        from .privacy import GOOGLE_REPLY_CACHE_VERSION, clear_google_reply_caches, disconnect_in_db

        with self.db() if _db is None else nullcontext(_db) as db:
            if _db is None:
                db.execute("BEGIN IMMEDIATE")
            if capability == "google" and provider_revision is not None:
                old = db.execute(
                    "SELECT revision,cached_reads_cleared FROM google_disconnects WHERE account_id=?",
                    (account_id,),
                ).fetchone()
                if old and old[0] >= provider_revision:
                    if old["revision"] == provider_revision and (
                        old["cached_reads_cleared"] < GOOGLE_REPLY_CACHE_VERSION
                    ):
                        clear_google_reply_caches(db, account_id, old_epochs_only=True)
                        db.execute(
                            "UPDATE google_disconnects SET cached_reads_cleared=? WHERE account_id=?",
                            (GOOGLE_REPLY_CACHE_VERSION, account_id),
                        )
                    return False
            if capability == "google":
                db.execute(
                    "DELETE FROM grants WHERE account_id=? AND (capability LIKE 'gmail.%' OR capability LIKE 'calendar.%')",
                    (account_id,),
                )
            elif capability in _READ_PROVIDER_OPERATIONS:
                # Explicit read-provider revocation is a host admission fence;
                # it does not need the protected key or touch another provider.
                self._advance_read_admission(db, capability, account_id)
                row = self._read_connection(db, capability, account_id)
                self._retire_read_data(db, capability, account_id)
                if row:
                    epoch = self._read_admission_epoch(db, capability, account_id, eligible=False)
                    self._save_read_connection(db, capability, account_id, row["revision"], epoch, "retired")
            else:
                db.execute("DELETE FROM grants WHERE account_id=? AND capability=?", (account_id, capability))
            db.execute(
                "UPDATE accounts SET epoch=epoch+1,number_verify_hash=NULL,number_verify_until=NULL WHERE id=?",
                (account_id,),
            )
            if capability == "google":
                disconnect_in_db(self, db, account_id)
                if provider_revision is not None:
                    db.execute(
                        "INSERT OR REPLACE INTO google_disconnects(account_id,revision,cached_reads_cleared) "
                        "VALUES(?,?,?)",
                        (account_id, provider_revision, GOOGLE_REPLY_CACHE_VERSION),
                    )
            return True

    def _migrate_read_admissions(self, db):
        """Retire legacy owner-epoch credentials instead of silently rebinding them.

        Both protected stores may contain an unapplied stage absent from this
        journal. Seeding strictly above the old global epoch fences it too.
        Additions and route triggers are installed in the serialized migration.
        """
        db.executemany(
            "INSERT OR IGNORE INTO external_read_namespaces(namespace) VALUES(?)",
            ((namespace,) for namespace in _READ_PROVIDER_OPERATIONS),
        )
        for account in db.execute("SELECT id,epoch FROM accounts").fetchall():
            account_id = account["id"]
            retired = []
            for namespace in _READ_PROVIDER_OPERATIONS:
                row = self._read_connection(db, namespace, account_id)
                epoch = max(account["epoch"], row["epoch"] if row else 0) + 1
                added = db.execute(
                    "INSERT OR IGNORE INTO external_read_admissions(namespace,account_id,epoch) VALUES(?,?,?)",
                    (namespace, account_id, epoch),
                ).rowcount
                if added and row and row["event"] == "connected":
                    retired.append((namespace, row["revision"], epoch))
            if retired:
                self._advance_read_context(db, account_id)
                for namespace, revision, epoch in retired:
                    self._retire_read_data(db, namespace, account_id)
                    self._save_read_connection(db, namespace, account_id, revision, epoch, "retired")
        # New owner rows have no prior credential. Existing owners' monotonic
        # admissions may never return to a former route/enable/provision value.
        db.execute(
            "CREATE TRIGGER IF NOT EXISTS external_read_owner_insert AFTER INSERT ON accounts BEGIN "
            "INSERT INTO external_read_admissions(namespace,account_id,epoch) "
            "SELECT namespace,NEW.id,0 FROM external_read_namespaces; END"
        )
        db.execute("""CREATE TRIGGER IF NOT EXISTS external_read_owner_change
            AFTER UPDATE OF owner,number,provider_account,sms_provider,enabled,provisioned ON accounts
            WHEN OLD.owner IS NOT NEW.owner OR OLD.number IS NOT NEW.number
              OR OLD.provider_account IS NOT NEW.provider_account OR OLD.sms_provider IS NOT NEW.sms_provider
              OR OLD.enabled IS NOT NEW.enabled OR OLD.provisioned IS NOT NEW.provisioned
            BEGIN
              UPDATE external_read_admissions SET epoch=epoch+1 WHERE account_id=NEW.id;
              UPDATE accounts SET epoch=epoch+1,number_verify_hash=NULL,number_verify_until=NULL
                WHERE id=NEW.id AND OLD.epoch=NEW.epoch AND OLD.enabled=1 AND OLD.provisioned=1;
            END""")

    @staticmethod
    def _read_admission_epoch(db, namespace, account_id, *, eligible=True):
        row = db.execute(
            "SELECT p.epoch FROM external_read_admissions p JOIN accounts a ON a.id=p.account_id "
            "WHERE p.namespace=? AND p.account_id=?"
            + (" AND a.enabled=1 AND a.provisioned=1 AND a.sms_provider!='local'" if eligible else ""),
            (namespace, account_id),
        ).fetchone()
        return row[0] if row else None

    def read_admission_epoch(self, namespace, account_id):
        with self.read_db() as db:
            return self._read_admission_epoch(db, namespace, account_id)

    def canvas_owner_epoch(self, account_id):
        return self.read_admission_epoch("canvas", account_id)

    def workspace_owner_epoch(self, account_id):
        return self.read_admission_epoch("google-workspace-read", account_id)

    def github_owner_epoch(self, account_id):
        return self.read_admission_epoch("github-read", account_id)

    @staticmethod
    def _read_connection_current(db, namespace, account_id, revision, admission):
        if (
            namespace not in _READ_PROVIDER_OPERATIONS
            or type(revision) is not int
            or type(admission) is not int
        ):
            return False
        row = Store._read_connection(db, namespace, account_id)
        current = Store._read_admission_epoch(db, namespace, account_id)
        return bool(
            row
            and current is not None
            and row["revision"] == revision
            and row["event"] == "connected"
            and row["epoch"] == current == admission
        )

    def read_connection_current(self, namespace, account_id, revision, admission, *, _db=None):
        """Require both protected grant metadata and shared journal admission."""
        with self.read_db() if _db is None else nullcontext(_db) as db:
            return self._read_connection_current(db, namespace, account_id, revision, admission)

    @staticmethod
    def _advance_read_context(db, account_id):
        db.execute(
            "UPDATE accounts SET epoch=epoch+1,number_verify_hash=NULL,number_verify_until=NULL WHERE id=?",
            (account_id,),
        )

    @staticmethod
    def _advance_read_admission(db, namespace, account_id):
        db.execute(
            "UPDATE external_read_admissions SET epoch=epoch+1 WHERE namespace=? AND account_id=?",
            (namespace, account_id),
        )

    @staticmethod
    def _read_connection(db, namespace, account_id):
        if namespace == "canvas":
            return db.execute(
                "SELECT revision,epoch,event FROM canvas_connections WHERE account_id=?", (account_id,)
            ).fetchone()
        return db.execute(
            "SELECT revision,epoch,event FROM external_read_connections WHERE namespace=? AND account_id=?",
            (namespace, account_id),
        ).fetchone()

    @staticmethod
    def _save_read_connection(db, namespace, account_id, revision, epoch, event):
        if namespace == "canvas":
            db.execute(
                "INSERT OR REPLACE INTO canvas_connections(account_id,revision,epoch,event) VALUES(?,?,?,?)",
                (account_id, revision, epoch, event),
            )
        else:
            db.execute(
                "INSERT OR REPLACE INTO external_read_connections(namespace,account_id,revision,epoch,event) VALUES(?,?,?,?,?)",
                (namespace, account_id, revision, epoch, event),
            )

    @staticmethod
    def _retire_read_data(db, namespace, account_id):
        from .privacy import clear_external_read_context

        operations = _READ_PROVIDER_OPERATIONS[namespace]
        db.execute(
            "DELETE FROM grants WHERE account_id=? AND capability IN (SELECT value FROM json_each(?))",
            (account_id, encode(sorted(operations))),
        )
        clear_external_read_context(db, account_id, namespace)

    def retire_invalid_read_connections(self, account_id, *, _db=None):
        """Clean stale copies after a route fence even without a manager loaded."""

        def stale(db):
            for namespace in _READ_PROVIDER_OPERATIONS:
                row = self._read_connection(db, namespace, account_id)
                epoch = self._read_admission_epoch(db, namespace, account_id, eligible=False)
                if row and row["event"] == "connected" and epoch is not None and row["epoch"] != epoch:
                    yield namespace, row["revision"], epoch

        if _db is None:
            with self.read_db() as db:
                if not any(stale(db)):
                    return
        with self.db() if _db is None else nullcontext(_db) as db:
            if _db is None:
                db.execute("BEGIN IMMEDIATE")
            for namespace, revision, epoch in stale(db):
                self._retire_read_data(db, namespace, account_id)
                self._save_read_connection(db, namespace, account_id, revision, epoch, "retired")

    def apply_canvas_connection_change(self, account_id, expected_epoch, revision, event):
        return self._apply_read_connection_change("canvas", account_id, expected_epoch, revision, event)

    def apply_external_read_connection_change(self, namespace, account_id, expected_epoch, revision, event):
        if namespace == "canvas":
            return None  # Existing Canvas uses its already-established four-argument callback.
        return self._apply_read_connection_change(namespace, account_id, expected_epoch, revision, event)

    def _apply_read_connection_change(self, namespace, account_id, expected_epoch, revision, event):
        """Idempotent host callback; external credential stage is already fenced."""
        if (
            namespace not in _READ_PROVIDER_OPERATIONS
            or type(expected_epoch) is not int
            or type(revision) is not int
            or revision <= 0
            or event not in {"connected", "revoked"}
        ):
            return None
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            current = self._read_admission_epoch(db, namespace, account_id)
            if current is None:
                return None
            old = self._read_connection(db, namespace, account_id)
            if old and old["revision"] == revision:
                return (
                    old["epoch"]
                    if old["event"] == event and old["epoch"] == current == expected_epoch + 1
                    else None
                )
            previous = old["revision"] if old else 0
            if (
                current != expected_epoch
                or revision <= previous
                or (event == "connected" and revision != previous + 1)
            ):
                return None
            epoch = expected_epoch + 1
            self._advance_read_admission(db, namespace, account_id)
            self._advance_read_context(db, account_id)
            self._retire_read_data(db, namespace, account_id)
            self._save_read_connection(db, namespace, account_id, revision, epoch, event)
            return epoch

    def retire_canvas_context(self, account_id, revision, expected_epoch):
        return self.retire_external_read_context("canvas", account_id, revision, expected_epoch)

    def retire_external_read_context(self, namespace, account_id, revision, expected_epoch):
        """Retire expired/epoch-invalid copies without deleting a credential."""
        if (
            namespace not in _READ_PROVIDER_OPERATIONS
            or type(revision) is not int
            or type(expected_epoch) is not int
        ):
            return False
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            current = self._read_admission_epoch(db, namespace, account_id)
            row = self._read_connection(db, namespace, account_id)
            if (
                current != expected_epoch
                or not row
                or row["revision"] != revision
                or row["event"] != "connected"
            ):
                return False
            epoch = expected_epoch + int(row["epoch"] == expected_epoch)
            if epoch != expected_epoch:
                self._advance_read_admission(db, namespace, account_id)
                self._advance_read_context(db, account_id)
            self._retire_read_data(db, namespace, account_id)
            self._save_read_connection(db, namespace, account_id, revision, epoch, "retired")
            return True

    def retire_stale_read_stage(self, namespace, account_id, revision, stage_epoch):
        """Fence a staged credential whose original admission is no longer valid.

        A callback which already advanced to the current epoch remains eligible
        for exact recovery. An unapplied older stage cannot be revived by that
        recovery, even if its protected credential is still pending.
        """
        if (
            namespace not in _READ_PROVIDER_OPERATIONS
            or type(revision) is not int
            or revision <= 0
            or type(stage_epoch) is not int
        ):
            return False
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            current = self._read_admission_epoch(db, namespace, account_id, eligible=False)
            if current is None or current <= stage_epoch:
                return False
            row = self._read_connection(db, namespace, account_id)
            if row and row["revision"] > revision:
                return False
            if row and row["revision"] == revision:
                if row["event"] == "retired":
                    return True
                if row["epoch"] == current:
                    return False  # Shared callback won; exact manager recovery is still due.
            if row and row["event"] == "connected":
                self._retire_read_data(db, namespace, account_id)
            self._save_read_connection(db, namespace, account_id, revision, current, "retired")
            return True

    @staticmethod
    def external_read_binding(arguments):
        name = arguments.get("name")
        if type(name) is not str:
            return None
        spec = BY_OPERATION.get(name)
        if spec is None:
            return None
        if spec.namespace == "canvas":
            revision = arguments.get("canvas_revision")
            if "external_read" not in arguments and type(revision) is int and revision > 0:
                return "canvas", revision
        else:
            binding = arguments.get("external_read")
            if (
                "canvas_revision" not in arguments
                and type(binding) is dict
                and set(binding) == {"namespace", "revision"}
                and binding["namespace"] == spec.namespace
                and type(binding["revision"]) is int
                and binding["revision"] > 0
            ):
                return binding["namespace"], binding["revision"]
        return None

    @staticmethod
    def _bind_read_admission(db, account_id, name, fields):
        """Seal the admission from the shared journal, not the model or caller."""
        binding = Store.external_read_binding({"name": name, **fields})
        if binding is not None:
            fields["read_admission_epoch"] = Store._read_admission_epoch(db, binding[0], account_id)
        return fields

    @staticmethod
    def canvas_action_current(db, account_id, arguments):
        # Compatibility entry point: both old Canvas and new external bindings.
        name = arguments.get("name")
        if name == "tasks.task.complete" or {"tasks_completion_binding", "studio_completion_review"}.intersection(arguments):
            return False
        if name == "tasks.task.reschedule":
            from .tasks_reschedule_admission import current

            return not {
                "canvas_revision",
                "external_read",
                "read_admission_epoch",
                "tasks_create_binding",
                "todo_create_binding",
            }.intersection(arguments) and current(db, account_id, arguments.get("tasks_reschedule_binding"))
        if "tasks_reschedule_binding" in arguments or "studio_reschedule_review" in arguments:
            return False
        if name == "microsoft.todo.task.create":
            from .todo_create_admission import current

            return not {
                "canvas_revision",
                "external_read",
                "read_admission_epoch",
                "tasks_create_binding",
            }.intersection(arguments) and current(db, account_id, arguments.get("todo_create_binding"))
        if "todo_create_binding" in arguments:
            return False
        if name == "tasks.task.create":
            from .tasks_create_admission import current

            return not {"canvas_revision", "external_read", "read_admission_epoch"}.intersection(
                arguments
            ) and current(db, account_id, arguments.get("tasks_create_binding"))
        if "tasks_create_binding" in arguments:
            return False
        if read_target(name) is None:
            return not {"canvas_revision", "external_read", "read_admission_epoch"}.intersection(arguments)
        binding = Store.external_read_binding(arguments)
        if binding is None:
            return False
        namespace, revision = binding
        return Store._read_connection_current(
            db, namespace, account_id, revision, arguments.get("read_admission_epoch")
        )

    @staticmethod
    def canvas_source_current(db, account_id, task_id, arguments):
        if arguments.get("name") not in _EXTERNAL_READ_NOTICES:
            return True
        from .presence import current_db, private_action

        return not private_action(db, account_id, task_id) and any(
            current_db(db, account_id, event_id)
            for (event_id,) in db.execute(
                "SELECT event_id FROM owner_action_links WHERE account_id=? AND action_id=?",
                (account_id, task_id),
            )
        )

    @staticmethod
    def external_read_receipt_current(db, account_id, epoch, arguments, receipt):
        binding = Store.external_read_binding(arguments)
        if (
            binding is None
            or not Store.canvas_action_current(db, account_id, arguments)
            or db.execute(
                "SELECT 1 FROM accounts WHERE id=? AND epoch=? AND enabled=1", (account_id, epoch)
            ).fetchone()
            is None
            or type(receipt) is not dict
        ):
            return False
        namespace, revision = binding
        spec = BY_OPERATION.get(arguments.get("name"))
        if spec is None or spec.namespace != namespace:
            return False
        if spec.metadata_retention == "transient-only":
            from .transient_read import audit_receipt_matches

            # Only generic host audit for an exact local review. The full
            # provider evidence has already been validated in the executor;
            # no provider data or reusable receipt is admitted to this store.
            return type(arguments.get("local_review")) is dict and audit_receipt_matches(
                receipt, spec.provider, arguments["name"]
            )
        if type(receipt.get("data")) is not dict:
            return False
        data = receipt["data"]
        return (
            receipt.get("provider") == _READ_PROVIDER_NAMES[namespace]
            and receipt.get("operation") == arguments["name"]
            and receipt.get("verified") is True
            and data.get("connection_revision") == revision
            and data.get("account_id") == account_id
            and type(data.get("admission_epoch")) is int
            and data["admission_epoch"] == arguments["read_admission_epoch"]
            and type(data.get("account_epoch")) is int
            and data["account_epoch"] == data["admission_epoch"]
            and type(data.get("task_epoch")) is int
            and data["task_epoch"] == epoch
            and data.get("grant_namespace") == namespace
        )

    def permitted(self, account_id, capability, args, *, _db=None):
        with self.db() if _db is None else nullcontext(_db) as db:
            row = db.execute(
                "SELECT * FROM grants WHERE account_id=? AND capability=? AND expires>?",
                (account_id, capability, self.clock()),
            ).fetchone()
        if row is None:
            return False
        constraints = json.loads(row["constraints_json"])
        # Closed equality/allow-list constraints. No model-supplied wildcard semantics.
        for key, expected in constraints.items():
            actual = args.get(key)
            if isinstance(expected, list):
                values = actual if isinstance(actual, list) else [actual]
                if not values or any(v not in expected for v in values):
                    return False
            elif actual != expected:
                return False
        return True

    def approve(self, account_id, task_id, **source):
        return self.approve_with_result(account_id, task_id, **source) == "approved"

    def approve_with_result(
        self,
        account_id,
        task_id,
        *,
        source_current=None,
        source_event_id=None,
        source_transport=None,
        source_messages_binding=None,
        source_local=None,
    ):
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            from .messages import approval_matches_review
            from .privacy import blocked
            from .presence import home_review_context_current, home_review_online, private_action

            if blocked(db, account_id, task_id) or not home_review_online(db, account_id, task_id):
                return "unavailable"
            now = self.clock()
            from .revisions import held

            if held(db, task_id):
                return "unavailable"
            frozen = db.execute(
                "SELECT t.id,t.account_id,t.args,t.action_digest,t.parent,t.epoch,t.due,a.sms_provider "
                "FROM tasks t JOIN accounts a ON a.id=t.account_id "
                "WHERE t.account_id=? AND t.id=? AND t.kind='action' AND " + _APPROVAL_CANDIDATE + " "
                "AND t.expires>? AND t.epoch=a.epoch",
                (account_id, task_id, now),
            ).fetchone()
            if frozen is None:
                return "unavailable"
            if not home_review_context_current(db, account_id, task_id, source_event_id=source_event_id):
                return "unavailable"
            arguments = json.loads(frozen["args"])
            if arguments.get("name") in {"tasks.task.reschedule", "tasks.task.complete"}:
                return "unavailable"
            digest = _action_digest(account_id, task_id, arguments)
            if frozen["action_digest"] not in (None, digest):
                return "unavailable"
            if "local_review" in arguments:
                # A carrier command, spoken/text transcript, or legacy direct
                # approval can never authorize an on-device review.
                from .local_review import approval_source_matches

                if (
                    source_current is None
                    or source_event_id is not None
                    or source_transport is not None
                    or source_messages_binding is not None
                    or frozen["action_digest"] != digest
                    or not approval_source_matches(
                        db, account_id, task_id, arguments, digest, source_local, now
                    )
                ):
                    return "unavailable"
            elif source_local is not None:
                return "unavailable"
            if source_messages_binding is not None and (source_event_id is None or source_current is None):
                return "unavailable"
            if not approval_matches_review(arguments, source_messages_binding):
                return "unavailable"
            if "review_format" in arguments and (
                source_messages_binding is None
                or source_transport not in {"RCS", "iMessage"}
                or _native_review_matches(db, account_id, task_id, arguments) != source_transport
            ):
                return "unavailable"
            if self._google_change_blocks(db, account_id, arguments.get("name")):
                return "unavailable"
            if not self.canvas_action_current(db, account_id, arguments) or not self.canvas_source_current(
                db, account_id, task_id, arguments
            ):
                return "unavailable"
            from .contacts import current as contact_current
            from .calendar_plan import invitees_current

            if not contact_current(db, account_id, arguments, now):
                return REVIEW_CONTACT_STALE
            if not self._mail_literal_valid(db, account_id, task_id, arguments) or not invitees_current(
                db, account_id, task_id, arguments
            ):
                return "unavailable"
            if arguments.get("calendar_plan") is not None:
                from .calendar_plan import review_valid, validate_dispatch

                if not review_valid(db, account_id, task_id, arguments["name"], arguments["arguments"]):
                    return "unavailable"
                from .contracts import ProviderError

                try:
                    validate_dispatch(self, self.task(task_id))
                except ProviderError:
                    return "unavailable"
            if (
                not self.calendar_entry_current(db, account_id, task_id, arguments)
                or not self.calendar_offer_current(db, account_id, task_id, arguments)
                or not self.gmail_reply_source_current(db, account_id, task_id, arguments)
                or not self.combined_day_plan_current(db, account_id, task_id, arguments)
                or not self.calendar_reschedule_source_current(db, account_id, task_id, arguments)
                or not self.calendar_reminder_source_current(db, account_id, task_id, arguments)
                or not self.briefing_now_source_current(db,account_id,task_id,arguments)
                or not self.lead_send_source_current(db,account_id,task_id,arguments)
                or not self.draft_send_source_current(db,account_id,task_id,arguments)
                or not self.reminder_replace_source_current(db, account_id, task_id, arguments)
                or not self.task_reminder_source_current(db,account_id,task_id,arguments)
                or not self.task_calendar_source_current(db, account_id, task_id, arguments)
                or not self.calendar_task_source_current(db, account_id, task_id, arguments)
                or not self.gmail_calendar_source_current(db, account_id, task_id, arguments)
                or not self.gmail_reminder_source_current(db, account_id, task_id, arguments)
                or not self.calendar_cancel_source_current(db, account_id, task_id, arguments)
            ):
                return "unavailable"
            if (
                type(arguments.get("calendar_offer")) is dict
                and arguments["calendar_offer"].get("version") == "calendar-offer-text-v1"
            ):
                text_proof = arguments["calendar_offer"]
                expected_transport = text_proof.get("transport")
                actual_transport = (
                    source_transport if source_transport is not None else frozen["sms_provider"]
                )
                if (
                    source_local is not None
                    or source_current is None
                    or source_event_id is None
                    or source_messages_binding != text_proof.get("binding")
                    or actual_transport != expected_transport
                ):
                    return "unavailable"
                from .presence import current_db

                exact_source = db.execute(
                    "SELECT m.content FROM messages m JOIN receipts r ON r.account_id=m.account_id AND r.event_id=m.event_id "
                    "JOIN normal_turns n ON n.account_id=m.account_id AND n.event_id=m.event_id "
                    "WHERE m.account_id=? AND m.event_id=? AND m.role='user'",
                    (account_id, source_event_id),
                ).fetchone()
                approval_command = (
                    EXACT_REVIEW_COMMAND.fullmatch(exact_source[0].strip())
                    if exact_source is not None
                    else None
                )
                if (
                    approval_command is None
                    or approval_command[1].lower() != "approve"
                    or approval_command[2].lower() != task_id
                    or not current_db(db, account_id, source_event_id)
                ):
                    return "unavailable"
            provider = frozen["sms_provider"]
            if provider == "local":
                return "unavailable"
            approved_at = now
            if "local_review" not in arguments and (
                provider == "bandwidth" or "messages_binding" in arguments
            ):
                refusal, approved_at = self._review_delivery_refusal(
                    db, account_id, task_id, provider, source_event_id, source_transport, now
                )
                if refusal is not None:
                    if refusal == "unavailable":
                        return refusal
                    if (
                        private_action(db, account_id, task_id)
                        or (source_messages_binding is not None and "messages_binding" not in arguments)
                        or (source_current is not None and not source_current())
                    ):
                        return "unavailable"
                    return refusal
            if source_current is not None and not source_current():
                return "unavailable"
            deadline = now + (
                120
                if arguments.get("name") in {"tasks.task.create", "microsoft.todo.task.create"}
                else APPROVAL_SECONDS
            )
            if "calendar_offer" in arguments:
                deadline = min(deadline, arguments["calendar_offer"]["expires_at"])
            if "gmail_reply_source" in arguments:
                deadline = min(deadline, arguments["gmail_reply_source"]["expires_at"])
            if "combined_day_plan" in arguments:
                deadline = min(deadline, arguments["combined_day_plan"]["expires_at"])
            if "calendar_cancel_source" in arguments:
                deadline = min(deadline, arguments["calendar_cancel_source"]["expires_at"])
                if deadline <= now:
                    return "unavailable"
            if "briefing_now_source" in arguments:
                deadline=min(deadline,arguments["briefing_now_source"]["expires_at"])
                if deadline<=now:
                    return "unavailable"
            if "draft_send_source" in arguments:
                deadline=min(deadline,arguments["draft_send_source"]["expires_at"])
                if deadline<=now:
                    return "unavailable"
            if "reminder_replace_source" in arguments:
                deadline = min(deadline, arguments["reminder_replace_source"]["expires_at"])
                if deadline <= now:
                    return "unavailable"
            if "task_reminder_source" in arguments:
                deadline=min(deadline,arguments["task_reminder_source"]["expires_at"])
                if deadline<=now:
                    return "unavailable"
            if "task_calendar_source" in arguments:
                deadline = min(deadline, arguments["task_calendar_source"]["expires_at"])
                if deadline <= now:
                    return "unavailable"
            if "calendar_task_source" in arguments:
                deadline = min(deadline, arguments["calendar_task_source"]["expires_at"])
                if deadline <= now:
                    return "unavailable"
            if "gmail_calendar_source" in arguments:
                deadline = min(deadline, arguments["gmail_calendar_source"]["expires_at"])
                if deadline <= now:
                    return "unavailable"
            if "gmail_reminder_source" in arguments:
                deadline = min(deadline, arguments["gmail_reminder_source"]["expires_at"])
                if deadline <= now:
                    return "unavailable"
            if "calendar_reminder_source" in arguments:
                deadline = min(deadline, arguments["calendar_reminder_source"]["expires_at"])
                if deadline <= now:
                    return "unavailable"
            if "calendar_reschedule_source" in arguments:
                deadline = min(deadline, arguments["calendar_reschedule_source"]["expires_at"])
                if deadline <= now:
                    return "unavailable"
            if "lead_workflow" in arguments:
                if (
                    source_event_id is not None
                    and provider != "bandwidth"
                    and "messages_binding" not in arguments
                ):
                    receipt = db.execute(
                        "SELECT created FROM receipts WHERE account_id=? AND event_id=?",
                        (account_id, source_event_id),
                    ).fetchone()
                    if receipt is None:
                        return "unavailable"
                    approved_at = min(approved_at, receipt["created"])
                deadline = approved_at + APPROVAL_SECONDS
                problem = _lead_approval_problem(db, frozen, arguments, deadline)
                if problem is not None:
                    return problem
                if deadline <= self.clock():
                    return "unavailable"
            elif frozen["action_digest"] is None and not _legacy_review_matches(db, frozen, arguments):
                return (
                    "unavailable"
                    if private_action(db, account_id, task_id)
                    else "approval_payload_unverified"
                )
            changed = db.execute(
                "UPDATE tasks AS t SET state='waiting',approved_until=?,approval_binding=?,action_digest=? "
                "WHERE id=? AND account_id=? AND " + _APPROVAL_CANDIDATE + " "
                "AND expires>? AND epoch=(SELECT epoch FROM accounts WHERE id=?)",
                (deadline, source_messages_binding, digest, task_id, account_id, now, account_id),
            ).rowcount
            if changed and "local_review" in arguments:
                db.execute(
                    "INSERT INTO activity(account_id,task_id,event,detail,created) "
                    "VALUES(?,?,'local-review-approved',?,?)",
                    (
                        account_id,
                        task_id,
                        encode({"digest": digest, "source": arguments["local_review"]}),
                        now,
                    ),
                )
        return "approved" if changed else "unavailable"

    def _review_delivery_refusal(self, db, account_id, task_id, provider, event_id, transport, now):
        reviews = review_delivery_parts(db, account_id, task_id)
        complete = bool(reviews) and all(review[0] == "delivered" for review in reviews)
        if event_id is None:
            return (None if complete else "unavailable"), now
        approval = db.execute(
            "SELECT created,bandwidth_created_at,rcs_sent_at,imessage_sent_at,telegram_sent_at FROM receipts "
            "WHERE account_id=? AND event_id=?",
            (account_id, event_id),
        ).fetchone()
        if approval is None:
            return "unavailable", now
        earliest = min(now, approval["created"])
        approval_clock = None
        if transport == "Telegram":
            # The Bot API has no general handset delivery notification. An
            # exact authenticated private reply-to relation may establish the
            # review was referenced, including an approval in that same reply.
            # Preserve actual observation time instead of backdating delivery.
            from .telegram_channel import review_reply_precedes_approval

            sent_at = approval["telegram_sent_at"]
            if not fresh_provider_time(sent_at, now):
                return "unavailable", now
            earliest = min(earliest, sent_at)
            if not complete or not review_reply_precedes_approval(
                db, account_id, task_id, event_id, earliest, sent_at
            ):
                return "review_delivery_unconfirmed", earliest
            return None, earliest
        if transport == "RCS":
            approval_clock = "rcs_sent_at"
        elif transport == "iMessage" and (
            approval["imessage_sent_at"] is not None or any(review[2] for review in reviews)
        ):
            approval_clock = "imessage_sent_at"
        elif transport is None and provider == "bandwidth":
            approval_clock = "bandwidth_created_at"
        if approval_clock:
            sent_at = approval[approval_clock]
            if not fresh_provider_time(sent_at, now):
                return "unavailable", now
            # Provider time and local arrival both follow the review.
            earliest = min(earliest, sent_at)
        delivered = [parse_provider_time(review[1]) for review in reviews]
        if not complete or any(at is None for at in delivered):
            return "review_delivery_unconfirmed", earliest
        if any(at is not None and at >= earliest for at in delivered):
            return "approval_before_review", earliest
        return None, earliest

    def cancel(self, account_id, task_id):
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            return self._cancel(db, account_id, task_id)

    def _cancel(self, db, account_id, task_id):
        if db.execute(
            "SELECT 1 FROM tasks WHERE id=? AND account_id=? AND kind='action' AND json_extract(args,'$.name') IN ('tasks.task.reschedule','tasks.task.complete')",
            (task_id, account_id),
        ).fetchone():
            return False
        # Issuing is an uncertainty boundary, not permission to ignore a later
        # owner cancellation. Fence later network calls without claiming undo.
        db.execute(
            "INSERT INTO activity(account_id,task_id,event,detail,created) "
            "SELECT account_id,id,'cancellation-requested','{}',? FROM tasks WHERE account_id=? AND id=? "
            "AND kind='action' AND stage='issuing' AND state IN ('running','uncertain') "
            "AND NOT EXISTS(SELECT 1 FROM activity WHERE account_id=? AND task_id=? AND event='cancellation-requested')",
            (self.clock(), account_id, task_id, account_id, task_id),
        )
        changed = db.execute(
            "UPDATE tasks SET state='cancelled',error='owner-cancelled' WHERE id=? AND account_id=? "
            "AND state IN ('proposed','waiting','running') AND stage!='issuing'",
            (task_id, account_id),
        ).rowcount
        changed += db.execute(
            "UPDATE schedules SET enabled=0 WHERE id=? AND account_id=? AND enabled=1",
            (task_id, account_id),
        ).rowcount
        # Cascade only pending descendants, never claim to cancel a submitted external effect.
        db.execute(
            "WITH RECURSIVE children(id) AS (SELECT id FROM tasks WHERE parent=? AND account_id=? "
            "UNION ALL SELECT t.id FROM tasks t JOIN children c ON t.parent=c.id WHERE t.account_id=?) "
            "UPDATE tasks SET state='cancelled',error='parent-cancelled' WHERE id IN (SELECT id FROM children) "
            "AND state IN ('proposed','waiting','running') AND stage!='issuing'",
            (task_id, account_id, account_id),
        )
        changed += db.execute("SELECT changes()").fetchone()[0]
        return bool(changed)

    def cancellation_requested(self, account_id, task_id):
        with self.db() as db:
            return bool(
                db.execute(
                    "SELECT 1 FROM activity WHERE account_id=? AND task_id=? AND event='cancellation-requested'",
                    (account_id, task_id),
                ).fetchone()
            )

    def queue_voice_handoff(
        self, account_id, event_id, current, *, binding, messages_current=None, allow_new=True
    ):
        """Queue a single owner contact from an explicit normal voice turn."""
        from .calendar_plan import (
            CALENDAR_HANDOFF_EVENTS,
            GUEST_QUESTION,
            calendar_handoff_deadline,
            calendar_handoff_draft,
        )
        from .contacts import mail_handoff_draft, mail_handoff_event
        from .policy import contact_decision
        from .presence import alias, current_db
        from .profiles import render_event
        from .revisions import control_name, control_text
        from .studio_conversation_focus import same_focus
        from .work_status import voice_handoff_focus

        key = VOICE_HANDOFF_KEY + event_id
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            account = db.execute(
                "SELECT id,epoch,preferences,sms_provider FROM accounts WHERE id=? AND enabled=1 AND provisioned=1",
                (account_id,),
            ).fetchone()
            turn = db.execute(
                "SELECT m.content FROM messages m JOIN normal_turns n "
                "ON n.account_id=m.account_id AND n.event_id=m.event_id "
                "WHERE m.account_id=? AND m.event_id=? AND m.role='user'",
                (account_id, event_id),
            ).fetchone()
            if (
                not account
                or not turn
                or control_name(control_text(turn[0], channel="voice")) != "text me instead"
                or not current()
                or not current_db(db, account_id, event_id)
            ):
                return None
            old = self._voice_handoff_state(db, account_id, event_id, messages_current)
            if old is not None:
                return old
            now, preferences = self.clock(), json.loads(account["preferences"])
            question = calendar_handoff_draft(db, account_id, event_id)
            if question and not any(
                self._earlier_voice_handoff_events(
                    db, account_id, event_id, question_event=question["event_id"]
                )
            ):
                question = None
            mail = None
            if (
                question is None
                and (event := mail_handoff_event(db, account_id, event_id))
                and any(self._earlier_voice_handoff_events(db, account_id, event_id, question_event=event))
            ):
                if binding is None and account["sms_provider"] != "bandwidth":
                    return None  # This SMS route supplies no authenticated inbound creation time.
                mail = mail_handoff_draft(db, account_id, event, preferences, now, binding)
                if mail is None:
                    return None
            focus = None if mail or question else voice_handoff_focus(self, db, account, event_id, now)
            for earlier in self._earlier_voice_handoff_events(db, account_id, event_id):
                original_id = identity(account_id, "sms", VOICE_HANDOFF_KEY + earlier[0])
                original = self._voice_handoff_row(db, account_id, original_id)
                if original is None:
                    continue
                state = original["state"]
                pending = state in {"waiting", "running"} and (
                    original["stage"] == "issuing" or original["expires"] > now
                )
                if (pending or state in {"submitted", "uncertain", "delivered"}) and (
                    original["current"]
                    and current_db(db, account_id, original_id)
                    and same_focus(db, account_id, event_id, original_id)
                ):
                    if (
                        json.loads(original["calendar_handoff"] or "null") != question
                        or json.loads(original["mail_handoff"] or "null") != (mail[0] if mail else None)
                        or json.loads(original["status_handoff"] or "null") != focus
                    ):
                        if state != "delivered":
                            return None
                        break
                    db.execute(
                        "INSERT INTO voice_handoff_reuses VALUES(?,?,?)", (account_id, event_id, original_id)
                    )
                    return self._voice_handoff_state(db, account_id, event_id, messages_current)
                break
            if not allow_new or not contact_decision(preferences, now)["allowed"]:
                return None
            event = (
                CALENDAR_HANDOFF_EVENTS[question.get("question", GUEST_QUESTION)]
                if question
                else "text_handoff"
            )
            args = {"body": render_event(event, preferences=preferences), "voice_handoff": True}
            expires = now + VOICE_HANDOFF_TTL
            if mail:
                proof, body, deadline = mail
                expires = min(expires, deadline)
                args.update(body=body, mail_handoff=proof)
            elif question:
                deadline = calendar_handoff_deadline(db, account_id, question)
                if deadline is None or deadline <= now:
                    return None
                expires = min(expires, deadline)
                args["calendar_handoff"] = question
            elif focus is not None:
                args["status_handoff"] = focus
            if binding is not None:
                args["messages_binding"] = binding
            task_id = self._enqueue(db, account_id, "sms", args, key)
            alias(db, account_id, event_id, task_id)
            db.execute("UPDATE tasks SET expires=? WHERE id=?", (expires, task_id))
            return "waiting"

    @staticmethod
    def _earlier_voice_handoff_events(db, account_id, event_id, *, question_event=None):
        from .studio_conversation_focus import same_focus

        if event_id.startswith("local-voice:"):
            table, scope, order = "local_voice_turns", "session_id", "generation"
        elif event_id.startswith("voice:"):
            table, scope, order = "voice_events", "call_sid", "sequence"
        else:
            return ()
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
            return ()
        match = "AND p.event_id=?" if question_event else "AND m.content LIKE '%text me instead%'"
        rows = db.execute(
            f"SELECT p.event_id FROM {table} t JOIN {table} p ON p.account_id=t.account_id "
            f"AND p.{scope}=t.{scope} AND p.{order}<t.{order} "
            "JOIN messages m ON m.account_id=p.account_id AND m.event_id=p.event_id AND m.role='user' "
            f"WHERE t.account_id=? AND t.event_id=? {match} ORDER BY p.{order} DESC",
            (account_id, event_id, question_event) if question_event else (account_id, event_id),
        )
        return [row for row in rows if same_focus(db, account_id, event_id, row[0])]

    def voice_handoff_state(self, account_id, event_id, *, messages_current=None, timeout=None):
        with self.read_db(timeout=timeout) as db:
            return self._voice_handoff_state(db, account_id, event_id, messages_current)

    @staticmethod
    def _voice_handoff_row(db, account_id, task_id):
        return db.execute(
            "SELECT t.id,t.state,t.stage,t.expires,a.enabled,a.provisioned,a.preferences,t.epoch=a.epoch AS current,"
            "json_extract(t.args,'$.messages_binding') AS binding,"
            "COALESCE(json_extract(t.args,'$.calendar_handoff'),"
            "json_extract(t.args,'$.calendar_guest_handoff')) AS calendar_handoff,"
            "json_extract(t.args,'$.mail_handoff') AS mail_handoff,json_extract(t.args,'$.body') AS body,"
            "json_extract(t.args,'$.status_handoff') AS status_handoff,"
            "CASE WHEN json_extract(t.result,'$.delivery')='delivered' "
            "THEN json_extract(t.result,'$.retrieved_at') END AS retrieved "
            "FROM tasks t JOIN accounts a ON a.id=t.account_id WHERE t.id=? AND t.account_id=? "
            "AND t.kind='sms' AND json_extract(t.args,'$.voice_handoff')=1",
            (task_id, account_id),
        ).fetchone()

    @staticmethod
    def _voice_handoff_for_event(db, account_id, event_id):
        reuse = db.execute(
            "SELECT task_id FROM voice_handoff_reuses WHERE account_id=? AND event_id=?",
            (account_id, event_id),
        ).fetchone()
        task_id = reuse[0] if reuse else identity(account_id, "sms", VOICE_HANDOFF_KEY + event_id)
        return Store._voice_handoff_row(db, account_id, task_id), reuse is not None

    @staticmethod
    def calendar_handoff_task(db, account_id, event_id):
        if not event_id.startswith(("local-voice:", "voice:")):
            return None
        from .presence import current_db

        row, _ = Store._voice_handoff_for_event(db, account_id, event_id)
        if row and row["calendar_handoff"] and row["current"] and current_db(db, account_id, event_id):
            return row
        return None

    @staticmethod
    def mail_handoff_task(db, account_id, event_id):
        if event_id.startswith(("local-voice:", "voice:")):
            row, _ = Store._voice_handoff_for_event(db, account_id, event_id)
            if row and row["mail_handoff"]:
                return row
        return None

    def _voice_handoff_state(self, db, account_id, event_id, messages_current):
        from .policy import contact_decision
        from .presence import current_db

        row, reused = self._voice_handoff_for_event(db, account_id, event_id)
        if row is None:
            return None
        if (
            not (row["enabled"] and row["provisioned"] and row["current"])
            or not current_db(db, account_id, row["id"])
            or (reused and not current_db(db, account_id, event_id))
        ):
            return "unavailable"
        state, binding = row["state"], row["binding"]
        now = self.clock()
        question_unavailable = not _handoff_question_current(
            db,
            account_id,
            {
                "calendar_handoff": json.loads(row["calendar_handoff"] or "null"),
                "mail_handoff": json.loads(row["mail_handoff"] or "null"),
                "body": row["body"],
            },
            now,
        )
        if (state == "submitted" or (state == "running" and row["stage"] == "issuing")) and row[
            "expires"
        ] <= now:
            return "uncertain"
        if state in {"waiting", "running"} and row["stage"] != "issuing":
            if row["expires"] <= now or question_unavailable:
                return "expired"
            if not contact_decision(json.loads(row["preferences"]), now)["allowed"] or (
                binding is not None and not (messages_current and messages_current(binding))
            ):
                return "unavailable"
        if state == "delivered" and question_unavailable:
            return (
                VOICE_HANDOFF_DELIVERED_WITHOUT_RECIPIENT
                if row["mail_handoff"]
                else VOICE_HANDOFF_DELIVERED_WITHOUT_QUESTION
            )
        if (
            state == "delivered"
            and binding is not None
            and not (messages_current and messages_current(binding))
        ):
            return VOICE_HANDOFF_DELIVERED_WITHOUT_ROUTE
        return state

    def propose_from_channel(
        self,
        account_id,
        event_id,
        name,
        args,
        *,
        current,
        source="voice",
        revision_id=None,
        current_calendar_event=None,
        calendar_plan=None,
        mail_contact=None,
        messages_binding=None,
        mail_repair=False,
        mail_recipient_answer=None,
        local_review=False,
        canvas_revision=None,
        external_read=None,
        tasks_create_binding=None,
        todo_create_binding=None,
        calendar_entry=None,
        calendar_offer=None,
        gmail_reply_source=None,
        combined_day_plan=None,
        calendar_reschedule_source=None,
        calendar_reminder_source=None,
        draft_send_source=None,
        lead_send_source=None,
        briefing_now_source=None,
        reminder_replace_source=None,
        task_calendar_source=None,
        task_reminder_source=None,
        calendar_task_source=None,
        gmail_calendar_source=None,
        gmail_reminder_source=None,
        calendar_cancel_source=None,
        _db=None,
    ):
        """Atomically publish an exact review from an authenticated, still-current channel turn."""
        if name in {"tasks.task.reschedule", "tasks.task.complete"}:
            return None
        spec = BY_OPERATION.get(name)
        if name == "microsoft.todo.task.create":
            if not (
                local_review is True
                and source == "voice"
                and messages_binding is None
                and todo_create_binding is not None
                and tasks_create_binding is None
                and revision_id is None
            ):
                return None
        elif todo_create_binding is not None:
            return None
        if name == "tasks.task.create":
            if not (
                local_review is True
                and source == "voice"
                and messages_binding is None
                and tasks_create_binding is not None
            ):
                return None
        elif tasks_create_binding is not None:
            return None
        if (
            spec is not None
            and spec.metadata_retention == "transient-only"
            and not (local_review is True and source == "voice" and messages_binding is None)
        ):
            return None
        if len(name + encode(args)) > 1000:
            raise ValueError("action-too-long-for-sms-review")
        with self.db() if _db is None else nullcontext(_db) as db:
            if _db is None:
                db.execute("BEGIN IMMEDIATE")
            account = db.execute("SELECT enabled FROM accounts WHERE id=?", (account_id,)).fetchone()
            from .privacy import blocked

            if blocked(db, account_id, event_id):
                return None
            if not account or not account[0] or not current():
                return None
            from .studio_calendar_entry import (
                recognizes as calendar_form,
                source_current as calendar_form_current,
            )
            from .studio_calendar_entry import unresolved_same as unresolved_calendar_entry

            form_source = db.execute(
                "SELECT content FROM messages WHERE account_id=? AND event_id=? AND role='user'",
                (account_id, event_id),
            ).fetchone()
            from .studio_calendar_reschedule import (
                recognizes as selected_reschedule,
                source_current as reschedule_current,
                conflict as reschedule_conflict,
            )

            reschedule_requested = form_source is not None and selected_reschedule(form_source[0])
            if reschedule_requested or calendar_reschedule_source is not None:
                if not (
                    reschedule_requested
                    and calendar_reschedule_source is not None
                    and local_review is True
                    and source == "voice"
                    and messages_binding is None
                    and calendar_plan is None
                    and calendar_entry is None
                    and calendar_offer is None
                    and gmail_reply_source is None
                    and combined_day_plan is None
                    and revision_id is None
                    and mail_contact is None
                    and not mail_repair
                    and mail_recipient_answer is None
                    and reschedule_current(
                        db, account_id, event_id, name, args, calendar_reschedule_source, self.clock()
                    )
                    and not reschedule_conflict(db, account_id, args, calendar_reschedule_source)
                ):
                    return None
            from .studio_calendar_cancel import recognizes as selected_cancel, source_current as selected_cancel_current

            cancel_requested = form_source is not None and selected_cancel(form_source[0])
            if cancel_requested or calendar_cancel_source is not None or name == "calendar.cancel":
                if not (
                    cancel_requested and calendar_cancel_source is not None and name == "calendar.cancel"
                    and local_review is True and source == "voice" and messages_binding is None
                    and all(v is None for v in (calendar_plan,calendar_entry,calendar_offer,gmail_reply_source,combined_day_plan,calendar_reschedule_source,calendar_reminder_source,gmail_reminder_source,revision_id,mail_contact,mail_recipient_answer))
                    and not mail_repair
                    and selected_cancel_current(db, account_id, event_id, name, args, calendar_cancel_source, self.clock())
                ):
                    return None
            from .studio_briefing_now import recognizes as briefing_request,source_current as briefing_current,duplicate as briefing_duplicate
            briefing_requested=form_source is not None and briefing_request(form_source[0])
            if briefing_requested or briefing_now_source is not None or name=="briefing.prepare":
                if not (briefing_requested and briefing_now_source is not None and local_review is True and source=="voice" and messages_binding is None and
                        all(v is None for v in (calendar_plan,calendar_entry,calendar_offer,gmail_reply_source,combined_day_plan,calendar_reschedule_source,calendar_reminder_source,gmail_calendar_source,gmail_reminder_source,calendar_cancel_source,calendar_task_source,task_calendar_source,reminder_replace_source,draft_send_source,lead_send_source,revision_id,mail_contact,mail_recipient_answer,tasks_create_binding,todo_create_binding)) and not mail_repair and
                        briefing_current(db,account_id,event_id,name,args,briefing_now_source,self.clock()) and not briefing_duplicate(db,account_id,self.clock())):
                    return None
            from .studio_lead_send import recognizes as lead_send_request,source_current as lead_send_current,workflow_meta
            lead_send_requested = form_source is not None and lead_send_request(form_source[0])
            if lead_send_requested or lead_send_source is not None:
                if not (lead_send_requested and lead_send_source is not None and local_review is True and source=="voice" and messages_binding is None and
                        all(v is None for v in (calendar_plan,calendar_entry,calendar_offer,gmail_reply_source,combined_day_plan,calendar_reschedule_source,calendar_reminder_source,gmail_calendar_source,gmail_reminder_source,calendar_cancel_source,calendar_task_source,task_calendar_source,reminder_replace_source,draft_send_source,revision_id,mail_contact,mail_recipient_answer,tasks_create_binding,todo_create_binding)) and not mail_repair and
                        lead_send_current(db,account_id,event_id,name,args,lead_send_source,self.clock())):
                    return None
            from .studio_mail_drafts import recognizes as draft_review_request, source_current as draft_review_current
            draft_requested = form_source is not None and draft_review_request(form_source[0])
            if draft_requested or draft_send_source is not None:
                if not (draft_requested and draft_send_source is not None and local_review is True and source == "voice" and messages_binding is None
                        and all(v is None for v in (calendar_plan, calendar_entry, calendar_offer, gmail_reply_source, combined_day_plan, calendar_reschedule_source, calendar_reminder_source, gmail_calendar_source, gmail_reminder_source, calendar_cancel_source, calendar_task_source, task_calendar_source, reminder_replace_source, revision_id, mail_contact, mail_recipient_answer, tasks_create_binding, todo_create_binding)) and not mail_repair
                        and draft_review_current(db,account_id,event_id,name,args,draft_send_source,self.clock())):
                    return None
            from .studio_reminder_replace import recognizes as replacement_request, source_current as replacement_current, duplicate as replacement_duplicate
            replacement_requested = form_source is not None and replacement_request(form_source[0])
            if replacement_requested or reminder_replace_source is not None:
                if not (replacement_requested and reminder_replace_source is not None and local_review is True and source == "voice" and messages_binding is None
                        and all(v is None for v in (calendar_plan, calendar_entry, calendar_offer, gmail_reply_source, combined_day_plan, calendar_reschedule_source, calendar_reminder_source, gmail_calendar_source, gmail_reminder_source, calendar_cancel_source, calendar_task_source, task_calendar_source, revision_id, mail_contact, mail_recipient_answer, tasks_create_binding, todo_create_binding)) and not mail_repair
                        and replacement_current(db,account_id,event_id,name,args,reminder_replace_source,self.clock()) and not replacement_duplicate(db,account_id,reminder_replace_source)):
                    return None
            from .studio_task_reminder import recognizes as task_reminder_request,source_current as task_reminder_current,duplicate as task_reminder_duplicate
            task_reminder_requested=form_source is not None and task_reminder_request(form_source[0])
            if task_reminder_requested or task_reminder_source is not None:
                if not (task_reminder_requested and task_reminder_source is not None and local_review is True and source=="voice" and messages_binding is None and
                        all(v is None for v in (calendar_plan,calendar_entry,calendar_offer,gmail_reply_source,combined_day_plan,calendar_reschedule_source,calendar_reminder_source,gmail_calendar_source,gmail_reminder_source,calendar_cancel_source,calendar_task_source,task_calendar_source,reminder_replace_source,draft_send_source,lead_send_source,briefing_now_source,revision_id,mail_contact,mail_recipient_answer,tasks_create_binding,todo_create_binding)) and not mail_repair and
                        task_reminder_current(db,account_id,event_id,name,args,task_reminder_source,self.clock()) and not task_reminder_duplicate(db,account_id,args,task_reminder_source,self.clock())):
                    return None
            from .studio_task_calendar import recognizes as task_calendar_request, source_current as task_calendar_current, duplicate as task_calendar_duplicate
            task_calendar_requested = form_source is not None and task_calendar_request(form_source[0])
            if task_calendar_requested or task_calendar_source is not None:
                if not (task_calendar_requested and task_calendar_source is not None and local_review is True and source == "voice" and messages_binding is None
                    and all(v is None for v in (calendar_plan, calendar_entry, calendar_offer, gmail_reply_source, combined_day_plan, calendar_reschedule_source, calendar_reminder_source, gmail_calendar_source, gmail_reminder_source, calendar_cancel_source, calendar_task_source, revision_id, mail_contact, mail_recipient_answer, tasks_create_binding, todo_create_binding)) and not mail_repair
                    and task_calendar_current(db,account_id,event_id,name,args,task_calendar_source,self.clock()) and not task_calendar_duplicate(db,account_id,args,task_calendar_source) and not unresolved_calendar_entry(db,account_id,args)):
                    return None
            from .studio_calendar_task import recognizes as calendar_task_request, source_current as calendar_task_current, duplicate as calendar_task_duplicate
            selected_task_requested = form_source is not None and calendar_task_request(form_source[0])
            if selected_task_requested or calendar_task_source is not None:
                if not (selected_task_requested and calendar_task_source is not None and local_review is True and source == "voice" and messages_binding is None and tasks_create_binding is not None
                    and all(v is None for v in (calendar_plan, calendar_entry, calendar_offer, gmail_reply_source, combined_day_plan, calendar_reschedule_source, calendar_reminder_source, gmail_calendar_source, gmail_reminder_source, calendar_cancel_source, revision_id, mail_contact, mail_recipient_answer, todo_create_binding)) and not mail_repair
                    and calendar_task_current(db, account_id, event_id, name, args, calendar_task_source, self.clock())
                    and not calendar_task_duplicate(db, account_id, args, calendar_task_source)):
                    return None
            from .gmail_calendar_event import recognizes as gmail_calendar_request, answer_lane as gmail_calendar_answer, source_current as gmail_calendar_current, duplicate as gmail_calendar_duplicate
            gmail_calendar_requested = form_source is not None and (gmail_calendar_request(form_source[0]) or (local_review is True and source == "voice" and gmail_calendar_answer(db, account_id, event_id)))
            if gmail_calendar_requested or gmail_calendar_source is not None:
                if not (
                    gmail_calendar_requested and gmail_calendar_source is not None
                    and local_review is True and source == "voice" and messages_binding is None
                    and all(v is None for v in (calendar_plan, calendar_entry, calendar_offer, gmail_reply_source, combined_day_plan, calendar_reschedule_source, calendar_reminder_source, gmail_reminder_source, calendar_cancel_source, revision_id, mail_contact, mail_recipient_answer))
                    and not mail_repair
                    and gmail_calendar_current(db, account_id, event_id, name, args, gmail_calendar_source, self.clock())
                    and not gmail_calendar_duplicate(db, account_id, args, gmail_calendar_source)
                    and not unresolved_calendar_entry(db, account_id, args)
                ):
                    return None
            from .gmail_followup_reminder import recognizes as gmail_reminder_request, answer_lane as gmail_reminder_answer, source_current as gmail_reminder_current, duplicate as gmail_reminder_duplicate

            gmail_reminder_requested = form_source is not None and (gmail_reminder_request(form_source[0]) or (local_review is True and source == "voice" and gmail_reminder_answer(db, account_id, event_id)))
            if gmail_reminder_requested or gmail_reminder_source is not None:
                if not (
                    gmail_reminder_requested and gmail_reminder_source is not None
                    and local_review is True and source == "voice" and messages_binding is None
                    and all(v is None for v in (calendar_plan,calendar_entry,calendar_offer,gmail_reply_source,combined_day_plan,calendar_reschedule_source,calendar_reminder_source,revision_id,mail_contact,mail_recipient_answer))
                    and not mail_repair
                    and gmail_reminder_current(db, account_id, event_id, name, args, gmail_reminder_source, self.clock())
                    and not gmail_reminder_duplicate(db, account_id, args, gmail_reminder_source)
                ):
                    return None
            from .studio_calendar_reminder import recognizes as reminder_from_event, source_current as selected_reminder_current, duplicate as selected_reminder_duplicate

            reminder_requested = form_source is not None and reminder_from_event(form_source[0])
            if reminder_requested or calendar_reminder_source is not None:
                if not (
                    reminder_requested and calendar_reminder_source is not None
                    and local_review is True and source == "voice" and messages_binding is None
                    and all(v is None for v in (calendar_plan,calendar_entry,calendar_offer,gmail_reply_source,combined_day_plan,calendar_reschedule_source,gmail_reminder_source,revision_id,mail_contact,mail_recipient_answer))
                    and not mail_repair
                    and selected_reminder_current(db, account_id, event_id, name, args, calendar_reminder_source, self.clock())
                    and not selected_reminder_duplicate(db, account_id, args, calendar_reminder_source)
                ):
                    return None
            from .studio_combined_day_plan import (
                recognizes as day_plan_request,
                source_current as day_plan_current,
            )

            day_plan_requested = form_source is not None and day_plan_request(form_source[0])
            if day_plan_requested or combined_day_plan is not None:
                if not (
                    day_plan_requested
                    and combined_day_plan is not None
                    and local_review is True
                    and source == "voice"
                    and messages_binding is None
                    and calendar_plan is None
                    and calendar_entry is None
                    and calendar_offer is None
                    and gmail_reply_source is None
                    and revision_id is None
                    and mail_contact is None
                    and not mail_repair
                    and mail_recipient_answer is None
                    and day_plan_current(
                        db, account_id, event_id, name, args, combined_day_plan, self.clock()
                    )
                ):
                    return None
            form_requested = form_source is not None and calendar_form(form_source[0])
            if form_requested or calendar_entry is not None:
                if not (
                    form_requested
                    and calendar_entry is not None
                    and local_review is True
                    and source == "voice"
                    and messages_binding is None
                    and calendar_plan is None
                    and revision_id is None
                    and calendar_form_current(
                        db, account_id, event_id, name, args, calendar_entry, self.clock()
                    )
                    and not unresolved_calendar_entry(db, account_id, args)
                ):
                    return None
            from .studio_calendar_offer import (
                recognizes as offer_form,
                source_current as offer_form_current,
                unresolved_same as unresolved_offer,
            )

            from . import calendar_offer_conversation as natural_offer

            natural_requested = form_source is not None and (
                natural_offer.recognizes(form_source[0])
                or natural_offer.requires_clarification(form_source[0])
                or (
                    natural_offer.answer_recognizes(form_source[0])
                    and natural_offer.answer_lane(db, account_id, event_id, self.clock(), require_fresh=False)
                )
            )
            offer_requested = form_source is not None and (offer_form(form_source[0]) or natural_requested)
            from .studio_gmail_reply import (
                recognizes as reply_form,
                source_current as reply_current,
                unresolved_same as unresolved_reply,
            )

            reply_requested = form_source is not None and reply_form(form_source[0])
            if reply_requested or gmail_reply_source is not None:
                if not (
                    reply_requested
                    and gmail_reply_source is not None
                    and local_review is True
                    and source == "voice"
                    and messages_binding is None
                    and calendar_plan is None
                    and calendar_entry is None
                    and calendar_offer is None
                    and revision_id is None
                    and mail_contact is None
                    and not mail_repair
                    and mail_recipient_answer is None
                    and reply_current(db, account_id, event_id, name, args, gmail_reply_source, self.clock())
                    and not unresolved_reply(db, account_id, args)
                ):
                    return None
            proof_current = natural_offer.source_current if natural_requested else offer_form_current
            if offer_requested or calendar_offer is not None:
                if not (
                    offer_requested
                    and calendar_offer is not None
                    and local_review is True
                    and source == "voice"
                    and messages_binding is None
                    and calendar_plan is None
                    and calendar_entry is None
                    and revision_id is None
                    and mail_contact is None
                    and not mail_repair
                    and mail_recipient_answer is None
                    and proof_current(db, account_id, event_id, name, args, calendar_offer, self.clock())
                    and not unresolved_offer(db, account_id, args)
                ):
                    return None
            canvas_binding = ({"canvas_revision": canvas_revision} if canvas_revision is not None else {}) | (
                {"external_read": external_read} if external_read is not None else {}
            )
            self._bind_read_admission(db, account_id, name, canvas_binding)
            if name == "tasks.task.create":
                from .studio_tasks_create import arguments as exact_tasks_create_arguments, unresolved_same
                from .contracts import ProviderError

                source_row = db.execute(
                    "SELECT content FROM messages WHERE account_id=? AND event_id=? AND role='user'",
                    (account_id, event_id),
                ).fetchone()
                try:
                    if (
                        source_row is None
                        or exact_tasks_create_arguments(source_row[0]) != args
                        or unresolved_same(db, account_id, args)
                    ):
                        return None
                except ProviderError:
                    return None
                canvas_binding["tasks_create_binding"] = tasks_create_binding
            if name == "microsoft.todo.task.create":
                from .studio_todo_create import arguments as exact_todo_arguments, unresolved_same
                from .contracts import ProviderError

                source_row = db.execute(
                    "SELECT m.content FROM messages m JOIN local_voice_turns t ON t.account_id=m.account_id AND t.event_id=m.event_id "
                    "JOIN studio_session_origins o ON o.session_id=t.session_id AND o.mode='normal' "
                    "WHERE m.account_id=? AND m.event_id=? AND m.role='user' AND t.state='generating'",
                    (account_id, event_id),
                ).fetchone()
                try:
                    if (
                        source_row is None
                        or exact_todo_arguments(source_row[0]) != args
                        or unresolved_same(db, account_id, args)
                    ):
                        return None
                except ProviderError:
                    return None
                canvas_binding["todo_create_binding"] = todo_create_binding
            if not self.canvas_action_current(db, account_id, {"name": name, **canvas_binding}):
                return None
            from .contacts import bind, bind_answer
            from .google import validate_mail_destination

            review_binding = None
            if local_review:
                from .local_review import bind_proposal

                if messages_binding is not None:
                    return None
                review_binding = bind_proposal(db, account_id, event_id, name, self.clock())
                if review_binding is None:
                    return None

            mail_literal = self._mail_literal(
                db, account_id, event_id, name, args, repaired=mail_repair, revision_id=revision_id
            )
            if mail_recipient_answer is not None:
                owner_turn = db.execute(
                    "SELECT content FROM messages WHERE account_id=? AND event_id=? AND role='user'",
                    (account_id, event_id),
                ).fetchone()
                from .contacts import ANSWER_UNAVAILABLE
                from .contracts import ProviderError

                if owner_turn is None or self._google_change_blocks(db, account_id, name):
                    raise ProviderError(ANSWER_UNAVAILABLE)
                contact = bind_answer(
                    db,
                    account_id,
                    {
                        "event_id": event_id,
                        "text": owner_turn[0],
                        "mail_recipient_answer": mail_recipient_answer,
                    },
                    name,
                    args,
                    self.clock(),
                    spoken=True,
                )
            else:
                contact = (
                    {}
                    if _has_recipient_revision(mail_literal)
                    else bind(
                        db,
                        account_id,
                        event_id,
                        name,
                        args,
                        mail_contact,
                        self.clock(),
                        revision_id=revision_id,
                    )
                )
            validate_mail_destination(name, args)
            self._calendar_proof(db, account_id, event_id, name, args, calendar_plan)
            action_id = self._enqueue(
                db,
                account_id,
                "action",
                {
                    "name": name,
                    "arguments": args,
                    "approval_required": True,
                    **canvas_binding,
                    **({"local_review": review_binding} if review_binding is not None else {}),
                    **contact,
                    **mail_literal,
                    **({"messages_binding": messages_binding} if messages_binding is not None else {}),
                    **(
                        {"voice_review_native": True}
                        if source == "voice" and messages_binding is not None
                        else {}
                    ),
                    **({"calendar_plan": calendar_plan} if calendar_plan is not None else {}),
                    **({"calendar_entry": calendar_entry} if calendar_entry is not None else {}),
                    **({"calendar_offer": calendar_offer} if calendar_offer is not None else {}),
                    **({"gmail_reply_source": gmail_reply_source} if gmail_reply_source is not None else {}),
                    **({"combined_day_plan": combined_day_plan} if combined_day_plan is not None else {}),
                    **({"calendar_reminder_source": calendar_reminder_source} if calendar_reminder_source is not None else {}),
                    **({"briefing_now_source":briefing_now_source} if briefing_now_source is not None else {}),
                    **({"lead_send_source":lead_send_source,"lead_workflow":workflow_meta(lead_send_source)} if lead_send_source is not None else {}),
                    **({"draft_send_source": draft_send_source} if draft_send_source is not None else {}),
                    **({"reminder_replace_source": reminder_replace_source} if reminder_replace_source is not None else {}),
                    **({"task_reminder_source":task_reminder_source} if task_reminder_source is not None else {}),
                    **({"task_calendar_source": task_calendar_source} if task_calendar_source is not None else {}),
                    **({"calendar_task_source": calendar_task_source} if calendar_task_source is not None else {}),
                    **({"gmail_calendar_source": gmail_calendar_source} if gmail_calendar_source is not None else {}),
                    **({"gmail_reminder_source": gmail_reminder_source} if gmail_reminder_source is not None else {}),
                    **({"calendar_cancel_source": calendar_cancel_source} if calendar_cancel_source is not None else {}),
                    **(
                        {"calendar_reschedule_source": calendar_reschedule_source}
                        if calendar_reschedule_source is not None
                        else {}
                    ),
                },
                source + ":" + event_id,
                state="proposed",
                expires=(
                    calendar_reschedule_source
                    or calendar_reminder_source
                    or briefing_now_source
                    or lead_send_source
                    or draft_send_source
                    or reminder_replace_source
                    or task_reminder_source
                    or task_calendar_source
                    or calendar_task_source
                    or gmail_calendar_source
                    or gmail_reminder_source
                    or calendar_cancel_source
                    or combined_day_plan
                    or gmail_reply_source
                    or calendar_offer
                    or {}
                ).get("expires_at"),
            )
            if lead_send_source is not None:
                from .studio_lead_send import link_review as link_lead_review
                link_lead_review(db,account_id,event_id,action_id,lead_send_source,self.clock())
            if draft_send_source is not None:
                from .studio_mail_drafts import link_review
                link_review(db,account_id,event_id,action_id,draft_send_source)
            saved = json.loads(db.execute("SELECT args FROM tasks WHERE id=?", (action_id,)).fetchone()[0])
            from .revisions import commit_replacement, link_action

            if revision_id:
                commit_replacement(
                    db, account_id, revision_id, action_id, name, args, current_event=current_calendar_event
                )
            link_action(db, account_id, event_id, action_id)
            if review_binding is None:
                preferences = json.loads(
                    db.execute("SELECT preferences FROM accounts WHERE id=?", (account_id,)).fetchone()[0]
                )
                review = review_text(saved["name"], saved["arguments"], action_id, False, preferences, source)
                self._enqueue(
                    db,
                    account_id,
                    "sms",
                    {
                        "body": review,
                        **({"mail_repair_review": action_id} if mail_repair else {}),
                        **(
                            {"calendar_repair_review": action_id}
                            if calendar_plan and "original_source_digest" in calendar_plan
                            else {}
                        ),
                        **(
                            {
                                "calendar_review_action": action_id,
                                "calendar_review_digest": saved["calendar_plan"]["payload_digest"],
                            }
                            if saved.get("calendar_plan") is not None
                            else {}
                        ),
                    },
                    action_id + ":review",
                    parent=action_id,
                )
            db.execute(
                "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,'channel-proposal',?,?)",
                (
                    account_id,
                    action_id,
                    encode(
                        {
                            "source": "local-browser" if review_binding is not None else source,
                            "event_id": event_id,
                        }
                    ),
                    self.clock(),
                ),
            )
            return action_id

    @staticmethod
    def _recipient_revision_fields(db, account_id, event_id, revision_id, address, replacement_id):
        from .contracts import ProviderError
        from .privacy import blocked

        original = db.execute(
            "SELECT t.id,t.args,t.action_digest,r.state,r.replacement_id FROM action_revisions r "
            "JOIN revision_turns v ON v.revision_id=r.id AND v.account_id=r.account_id "
            "JOIN tasks t ON t.id=r.target_id AND t.account_id=r.account_id AND t.epoch=r.epoch "
            "JOIN accounts a ON a.id=r.account_id AND a.epoch=r.epoch AND a.enabled=1 "
            "WHERE r.account_id=? AND r.id=? AND v.event_id=? AND t.kind='action' "
            "AND t.state='cancelled' AND t.stage='ready'",
            (account_id, revision_id, event_id),
        ).fetchone()
        states = {"ready", "awaiting-details"} if replacement_id is None else {"replacement-proposed"}
        if (
            original is None
            or original["state"] not in states
            or original["replacement_id"] != replacement_id
            or blocked(db, account_id, original["id"])
        ):
            raise ProviderError("mail-literal-payload-changed")
        previous = json.loads(original["args"])
        digest = _action_digest(account_id, original["id"], previous)
        if previous.get("name") != "gmail.send" or original["action_digest"] not in (None, digest):
            raise ProviderError("mail-literal-payload-changed")
        return {**previous["arguments"], "to": address}, digest

    @staticmethod
    def _mail_literal(
        db, account_id, event_id, name, args, *, repaired=False, revision_id=None, replacement_id=None
    ):
        from .contracts import ProviderError

        if name != "gmail.send" or event_id is None:
            if repaired:
                raise ProviderError("mail-literal-payload-changed")
            return {}
        from .policy import owner_mail_literals
        from .privacy import blocked

        source = db.execute(
            "SELECT content FROM messages WHERE account_id=? AND event_id=? AND role='user'",
            (account_id, event_id),
        ).fetchone()
        provenance = {}
        address = None
        if source is not None and revision_id is not None:
            from .revisions import recipient_only_address

            address = recipient_only_address(source[0])
        if repaired:
            from .revisions import preproposal_mail_fields

            correction = preproposal_mail_fields(db, account_id, event_id, source[0]) if source else None
            if correction is None:
                raise ProviderError("mail-literal-payload-changed")
            fields, previous_digest = correction
            provenance = {"original_source_digest": previous_digest}
        elif address is not None:
            fields, digest = Store._recipient_revision_fields(
                db, account_id, event_id, revision_id, address, replacement_id
            )
            if fields != args:
                raise ProviderError("mail-literal-payload-changed")
            provenance = {"recipient_revision_id": revision_id, "original_action_digest": digest}
        else:
            fields = owner_mail_literals(source[0]) if source else {}
        if not fields:
            return {}
        if any(args.get(key) != value for key, value in fields.items()) or blocked(db, account_id, event_id):
            raise ProviderError("mail-literal-payload-changed")
        return {
            "mail_literal": {
                "source_digest": hashlib.sha256(source[0].encode()).hexdigest(),
                "payload_digest": hashlib.sha256(encode(args).encode()).hexdigest(),
                **provenance,
            }
        }

    def _mail_literal_valid(self, db, account_id, task_id, args):
        name = args.get("name")
        if name != "gmail.send":
            return "mail_literal" not in args
        from .contracts import ProviderError

        rows = db.execute(
            "SELECT t.args,l.event_id,json_extract(parent.args,'$.event_id') AS legacy_event_id "
            "FROM tasks t LEFT JOIN owner_action_links l ON l.account_id=t.account_id AND l.action_id=t.id "
            "LEFT JOIN tasks parent ON parent.account_id=t.account_id AND parent.id=t.parent "
            "AND parent.kind='conversation' WHERE t.account_id=? AND t.id=?",
            (account_id, task_id),
        ).fetchall()
        if len(rows) != 1 or json.loads(rows[0]["args"]) != args:
            return False
        event_id = rows[0]["event_id"]
        if event_id is None and "mail_literal" not in args:
            event_id = rows[0]["legacy_event_id"]
        saved = args.get("mail_literal")
        repaired = type(saved) is dict and "original_source_digest" in saved
        revision_id = saved.get("recipient_revision_id") if _has_recipient_revision(args) else None
        try:
            proof = self._mail_literal(
                db,
                account_id,
                event_id,
                name,
                args["arguments"],
                repaired=repaired,
                revision_id=revision_id,
                replacement_id=task_id if revision_id is not None else None,
            )
        except ProviderError:
            return False
        # Older linked actions still have to agree with their original quoted fields.
        return "mail_literal" not in args or proof == {"mail_literal": args["mail_literal"]}

    def _repair_review_current(self, db, account_id, row):
        mail, calendar = row["mail_repair_review"], row["calendar_repair_review"]
        action_id = mail or calendar
        if action_id is None:
            return True
        action = db.execute(
            "SELECT args FROM tasks WHERE id=? AND account_id=? AND kind='action' "
            "AND state='proposed' AND epoch=? AND expires>?",
            (action_id, account_id, row["epoch"], self.clock()),
        ).fetchone()
        if action is None:
            return False
        args = json.loads(action[0])
        if mail is not None:
            proof = args.get("mail_literal")
            return (
                type(proof) is dict
                and "original_source_digest" in proof
                and self._mail_literal_valid(db, account_id, action_id, args)
            )
        from .contracts import ProviderError
        from .calendar_plan import PREPROPOSAL_REPAIR_VERSION

        proof = args.get("calendar_plan")
        if type(proof) is not dict or proof.get("version") != PREPROPOSAL_REPAIR_VERSION:
            return False
        try:
            self._calendar_proof(
                db, account_id, proof["source_event_id"], args["name"], args["arguments"], proof
            )
        except (KeyError, ProviderError):
            return False
        return True

    def _calendar_proof(self, db, account_id, event_id, name, args, metadata):
        if metadata is None:
            return
        from .calendar_plan import (
            PREPROPOSAL_REPAIR_VERSION,
            preproposal_date_plan,
            question_followup,
            source_turn,
            validate_saved,
        )
        from .google import CAPABILITIES
        from .privacy import blocked
        from .contracts import ProviderError

        if blocked(db, account_id, event_id):
            raise ProviderError("calendar-plan-source-unavailable")

        source = source_turn(db, account_id, event_id)
        account = db.execute("SELECT timezone FROM accounts WHERE id=?", (account_id,)).fetchone()
        if source is None or account is None:
            raise ProviderError("calendar-plan-source-unavailable")
        if not 0 <= self.clock() - source[1] < 86400:
            raise ProviderError("calendar-plan-needs-fresh-review")
        if type(metadata) is dict and metadata.get("version") == PREPROPOSAL_REPAIR_VERSION:
            expected = preproposal_date_plan(db, account_id, event_id, account[0], CAPABILITIES)
            if expected != ({"name": name, "arguments": args}, metadata):
                raise ProviderError("calendar-plan-needs-fresh-review")
            return
        validate_saved(
            metadata,
            name,
            args,
            event_id=event_id,
            source_created=source[1],
            source_text=source[0],
            owner_timezone=account[0],
            capabilities=CAPABILITIES,
            provider_time=source["provider_time"],
            followup=(
                question_followup(db, account_id, event_id, account[0], metadata.get("version"))
                if type(metadata) is dict
                else None
            ),
        )

    def calendar_entry_current(self, db, account_id, task_id, arguments):
        """Exact form marker cannot be added to another source, or dropped."""
        from .studio_calendar_entry import recognizes, source_current

        if arguments.get("name") != "calendar.create" and "calendar_entry" not in arguments:
            return True
        sources = db.execute(
            "SELECT m.event_id,m.content FROM owner_action_links l JOIN messages m "
            "ON m.account_id=l.account_id AND m.event_id=l.event_id AND m.role='user' "
            "WHERE l.account_id=? AND l.action_id=?",
            (account_id, task_id),
        ).fetchall()
        forms = [row for row in sources if recognizes(row["content"])]
        marker = arguments.get("local_review")
        if not forms and "calendar_entry" not in arguments:
            if type(marker) is dict and type(marker.get("event_id")) is str:
                source = db.execute(
                    "SELECT content FROM messages WHERE account_id=? AND event_id=? AND role='user'",
                    (account_id, marker["event_id"]),
                ).fetchone()
                if source is not None and recognizes(source[0]):
                    return False
            return True
        return (
            len(forms) == 1
            and type(marker) is dict
            and marker.get("event_id") == forms[0]["event_id"]
            and arguments.get("approval_required") is True
            and "messages_binding" not in arguments
            and "calendar_plan" not in arguments
            and source_current(
                db,
                account_id,
                marker["event_id"],
                arguments.get("name"),
                arguments.get("arguments"),
                arguments.get("calendar_entry"),
                self.clock(),
            )
        )

    def calendar_cancel_source_current(self, db, account_id, task_id, arguments, *, require_fresh=True):
        from .studio_calendar_cancel import source_current
        if arguments.get("name") != "calendar.cancel" and "calendar_cancel_source" not in arguments:
            return True
        marker = arguments.get("local_review")
        payload = arguments.get("arguments")
        metadata = arguments.get("calendar_cancel_source")
        rows = db.execute("SELECT l.event_id FROM owner_action_links l WHERE l.account_id=? AND l.action_id=?",(account_id,task_id)).fetchall()
        return bool(
            len(rows)==1 and type(marker) is dict and marker.get("event_id")==rows[0][0]
            and "messages_binding" not in arguments
            and source_current(db,account_id,rows[0][0],arguments.get("name"),payload,metadata,self.clock(),require_fresh=require_fresh,exclude=task_id)
        )

    def briefing_now_source_current(self,db,account_id,task_id,arguments,*,require_fresh=True):
        from .studio_briefing_now import recognizes,source_current
        if arguments.get("name")!="briefing.prepare" and "briefing_now_source" not in arguments:
            return True
        forms=db.execute("SELECT m.event_id,m.content FROM owner_action_links l JOIN messages m ON m.account_id=l.account_id AND m.event_id=l.event_id AND m.role='user' WHERE l.account_id=? AND l.action_id=?",(account_id,task_id)).fetchall()
        forms=[f for f in forms if recognizes(f["content"])]
        try:
            marker=arguments["local_review"]
            return len(forms)==1 and marker["event_id"]==forms[0]["event_id"] and source_current(db,account_id,forms[0]["event_id"],arguments["name"],arguments["arguments"],arguments["briefing_now_source"],self.clock(),require_fresh=require_fresh)
        except (KeyError,TypeError,ValueError):
            return False

    def lead_send_source_current(self,db,account_id,task_id,arguments):
        from .studio_lead_send import recognizes,source_current,workflow_meta
        marker=arguments.get("local_review")
        if arguments.get("name")!="gmail.send" and "lead_send_source" not in arguments:
            return True
        forms=db.execute("SELECT m.event_id,m.content FROM owner_action_links l JOIN messages m ON m.account_id=l.account_id AND m.event_id=l.event_id AND m.role='user' WHERE l.account_id=? AND l.action_id=?",(account_id,task_id)).fetchall()
        forms=[f for f in forms if recognizes(f["content"])]
        if not forms and "lead_send_source" not in arguments:
            return True
        try:
            meta=arguments["lead_send_source"]
            return (len(forms)==1 and type(marker) is dict and marker["event_id"]==forms[0]["event_id"] and arguments["lead_workflow"]==workflow_meta(meta) and source_current(db,account_id,forms[0]["event_id"],arguments.get("name"),arguments.get("arguments"),meta,self.clock(),action=task_id))
        except (KeyError,TypeError,ValueError):
            return False

    def draft_send_source_current(self,db,account_id,task_id,arguments):
        from .studio_mail_drafts import recognizes,source_current
        if arguments.get("name")!="gmail.send" and "draft_send_source" not in arguments:
            return True
        rows=db.execute("SELECT m.event_id,m.content FROM owner_action_links l JOIN messages m ON m.account_id=l.account_id AND m.event_id=l.event_id AND m.role='user' WHERE l.account_id=? AND l.action_id=?",(account_id,task_id)).fetchall()
        forms=[r for r in rows if recognizes(r["content"])]
        if not forms and "draft_send_source" not in arguments:
            return True
        marker=arguments.get("local_review")
        return bool(len(rows)==len(forms)==1 and type(marker) is dict and marker.get("event_id")==forms[0]["event_id"] and arguments.get("approval_required") is True and "messages_binding" not in arguments
                    and source_current(db,account_id,forms[0]["event_id"],arguments.get("name"),arguments.get("arguments"),arguments.get("draft_send_source"),self.clock(),action=task_id))

    def reminder_replace_source_current(self,db,account_id,task_id,arguments):
        from .studio_reminder_replace import recognizes, source_current, duplicate
        if arguments.get("name") != "reminder.create" and "reminder_replace_source" not in arguments:
            return True
        rows=db.execute("SELECT m.event_id,m.content FROM owner_action_links l JOIN messages m ON m.account_id=l.account_id AND m.event_id=l.event_id AND m.role='user' WHERE l.account_id=? AND l.action_id=?",(account_id,task_id)).fetchall()
        forms=[r for r in rows if recognizes(r["content"])]
        if not forms and "reminder_replace_source" not in arguments:
            return True
        marker=arguments.get("local_review")
        payload=arguments.get("arguments")
        metadata=arguments.get("reminder_replace_source")
        return bool(len(rows)==len(forms)==1 and type(marker) is dict and marker.get("event_id")==forms[0]["event_id"] and arguments.get("approval_required") is True and "messages_binding" not in arguments
                    and source_current(db,account_id,forms[0]["event_id"],arguments.get("name"),payload,metadata,self.clock()) and not duplicate(db,account_id,metadata,exclude=task_id))

    def task_reminder_source_current(self,db,account_id,task_id,arguments):
        from .studio_task_reminder import recognizes,source_current,duplicate
        if arguments.get("name")!="reminder.create" and "task_reminder_source" not in arguments:
            return True
        rows=db.execute("SELECT m.event_id,m.content FROM owner_action_links l JOIN messages m ON m.account_id=l.account_id AND m.event_id=l.event_id AND m.role='user' WHERE l.account_id=? AND l.action_id=?",(account_id,task_id)).fetchall()
        forms=[r for r in rows if recognizes(r["content"])]
        if not forms and "task_reminder_source" not in arguments:
            return True
        marker=arguments.get("local_review")
        payload=arguments.get("arguments")
        metadata=arguments.get("task_reminder_source")
        return bool(len(rows)==len(forms)==1 and type(marker) is dict and marker.get("event_id")==forms[0]["event_id"] and "messages_binding" not in arguments and source_current(db,account_id,forms[0]["event_id"],arguments.get("name"),payload,metadata,self.clock()) and not duplicate(db,account_id,payload,metadata,self.clock(),exclude=task_id))

    def task_calendar_source_current(self,db,account_id,task_id,arguments):
        from .studio_task_calendar import recognizes,source_current,duplicate
        if arguments.get("name") != "calendar.create" and "task_calendar_source" not in arguments:
            return True
        rows=db.execute("SELECT m.event_id,m.content FROM owner_action_links l JOIN messages m ON m.account_id=l.account_id AND m.event_id=l.event_id AND m.role='user' WHERE l.account_id=? AND l.action_id=?",(account_id,task_id)).fetchall()
        forms=[r for r in rows if recognizes(r["content"])]
        if not forms and "task_calendar_source" not in arguments:
            return True
        marker=arguments.get("local_review")
        payload=arguments.get("arguments")
        metadata=arguments.get("task_calendar_source")
        return bool(len(rows)==len(forms)==1 and type(marker) is dict and marker.get("event_id")==forms[0]["event_id"] and arguments.get("approval_required") is True and "messages_binding" not in arguments and "calendar_plan" not in arguments
                    and source_current(db,account_id,forms[0]["event_id"],arguments.get("name"),payload,metadata,self.clock()) and not duplicate(db,account_id,payload,metadata,exclude=task_id))

    def calendar_task_source_current(self, db, account_id, task_id, arguments):
        from .studio_calendar_task import recognizes, source_current, duplicate
        if arguments.get("name") != "tasks.task.create" and "calendar_task_source" not in arguments:
            return True
        rows = db.execute("SELECT m.event_id,m.content FROM owner_action_links l JOIN messages m ON m.account_id=l.account_id AND m.event_id=l.event_id AND m.role='user' WHERE l.account_id=? AND l.action_id=?",(account_id,task_id)).fetchall()
        forms = [r for r in rows if recognizes(r["content"])]
        if not forms and "calendar_task_source" not in arguments:
            return True
        marker = arguments.get("local_review")
        payload = arguments.get("arguments")
        metadata = arguments.get("calendar_task_source")
        return bool(len(rows)==len(forms)==1 and type(marker) is dict and marker.get("event_id")==forms[0]["event_id"] and arguments.get("approval_required") is True and "messages_binding" not in arguments and "calendar_plan" not in arguments
                    and source_current(db,account_id,forms[0]["event_id"],arguments.get("name"),payload,metadata,self.clock()) and not duplicate(db,account_id,payload,metadata,exclude=task_id))

    def gmail_calendar_source_current(self, db, account_id, task_id, arguments):
        from .gmail_calendar_event import recognizes, answer_lane, source_current, duplicate
        if arguments.get("name") != "calendar.create" and "gmail_calendar_source" not in arguments:
            return True
        rows = db.execute("SELECT m.event_id,m.content FROM owner_action_links l JOIN messages m ON m.account_id=l.account_id AND m.event_id=l.event_id AND m.role='user' WHERE l.account_id=? AND l.action_id=?",(account_id,task_id)).fetchall()
        forms = [row for row in rows if recognizes(row["content"]) or answer_lane(db,account_id,row["event_id"])]
        if not forms and "gmail_calendar_source" not in arguments:
            return True
        marker = arguments.get("local_review")
        payload = arguments.get("arguments")
        metadata = arguments.get("gmail_calendar_source")
        return bool(len(rows)==len(forms)==1 and type(marker) is dict and marker.get("event_id")==forms[0]["event_id"]
                    and arguments.get("approval_required") is True and "messages_binding" not in arguments and "calendar_plan" not in arguments
                    and source_current(db,account_id,forms[0]["event_id"],arguments.get("name"),payload,metadata,self.clock())
                    and not duplicate(db,account_id,payload,metadata,exclude=task_id))

    def gmail_reminder_source_current(self, db, account_id, task_id, arguments):
        from .gmail_followup_reminder import recognizes, answer_lane, source_current, duplicate
        if arguments.get("name") != "reminder.create" and "gmail_reminder_source" not in arguments:
            return True
        rows = db.execute(
            "SELECT m.event_id,m.content FROM owner_action_links l JOIN messages m ON m.account_id=l.account_id AND m.event_id=l.event_id AND m.role='user' WHERE l.account_id=? AND l.action_id=?",
            (account_id, task_id),
        ).fetchall()
        forms = [row for row in rows if recognizes(row["content"]) or answer_lane(db, account_id, row["event_id"])]
        if not forms and "gmail_reminder_source" not in arguments:
            return True
        marker = arguments.get("local_review")
        payload = arguments.get("arguments")
        metadata = arguments.get("gmail_reminder_source")
        return bool(
            len(rows) == len(forms) == 1 and type(marker) is dict and marker.get("event_id") == forms[0]["event_id"]
            and "messages_binding" not in arguments
            and source_current(db, account_id, forms[0]["event_id"], arguments.get("name"), payload, metadata, self.clock())
            and not duplicate(db, account_id, payload, metadata, exclude=task_id)
        )

    def calendar_reminder_source_current(self, db, account_id, task_id, arguments):
        from .studio_calendar_reminder import recognizes, source_current, duplicate
        if arguments.get("name") != "reminder.create" and "calendar_reminder_source" not in arguments:
            return True
        rows = db.execute(
            "SELECT m.event_id,m.content FROM owner_action_links l JOIN messages m ON m.account_id=l.account_id AND m.event_id=l.event_id AND m.role='user' WHERE l.account_id=? AND l.action_id=?",
            (account_id, task_id),
        ).fetchall()
        forms = [row for row in rows if recognizes(row["content"])]
        if not forms and "calendar_reminder_source" not in arguments:
            return True
        marker = arguments.get("local_review")
        payload = arguments.get("arguments")
        metadata = arguments.get("calendar_reminder_source")
        return bool(
            len(rows) == len(forms) == 1 and type(marker) is dict and marker.get("event_id") == forms[0]["event_id"]
            and "messages_binding" not in arguments
            and source_current(db, account_id, forms[0]["event_id"], arguments.get("name"), payload, metadata, self.clock())
            and not duplicate(db, account_id, payload, metadata, exclude=task_id)
        )

    def calendar_reschedule_source_current(self, db, account_id, task_id, arguments, *, require_fresh=True):
        from .studio_calendar_reschedule import recognizes, source_current, conflict

        if arguments.get("name") != "calendar.update" and "calendar_reschedule_source" not in arguments:
            return True
        rows = db.execute(
            "SELECT m.event_id,m.content FROM owner_action_links l JOIN messages m ON m.account_id=l.account_id AND m.event_id=l.event_id AND m.role='user' WHERE l.account_id=? AND l.action_id=?",
            (account_id, task_id),
        ).fetchall()
        forms = [row for row in rows if recognizes(row["content"])]
        if not forms and "calendar_reschedule_source" not in arguments:
            return True
        marker = arguments.get("local_review")
        payload = arguments.get("arguments")
        metadata = arguments.get("calendar_reschedule_source")
        return (
            len(rows) == len(forms) == 1
            and type(marker) is dict
            and marker.get("event_id") == forms[0]["event_id"]
            and "messages_binding" not in arguments
            and source_current(
                db,
                account_id,
                forms[0]["event_id"],
                arguments.get("name"),
                payload,
                metadata,
                self.clock(),
                require_fresh=require_fresh,
            )
            and (not require_fresh or not conflict(db, account_id, payload, metadata, exclude=task_id))
        )

    def combined_day_plan_current(self, db, account_id, task_id, arguments, *, require_fresh=True):
        from .studio_combined_day_plan import recognizes, source_current

        if arguments.get("name") != "calendar.list" and "combined_day_plan" not in arguments:
            return True
        rows = db.execute(
            "SELECT m.event_id,m.content FROM owner_action_links l JOIN messages m "
            "ON m.account_id=l.account_id AND m.event_id=l.event_id AND m.role='user' "
            "WHERE l.account_id=? AND l.action_id=?",
            (account_id, task_id),
        ).fetchall()
        forms = [row for row in rows if recognizes(row["content"])]
        if not forms and "combined_day_plan" not in arguments:
            return True
        marker = arguments.get("local_review")
        return (
            len(rows) == len(forms) == 1
            and type(marker) is dict
            and marker.get("event_id") == forms[0]["event_id"]
            and "messages_binding" not in arguments
            and source_current(
                db,
                account_id,
                forms[0]["event_id"],
                arguments.get("name"),
                arguments.get("arguments"),
                arguments.get("combined_day_plan"),
                self.clock(),
                require_fresh=require_fresh,
            )
        )

    def gmail_reply_source_current(self, db, account_id, task_id, arguments, *, require_fresh=True):
        """Reject stripped or changed exact reply provenance."""
        from .studio_gmail_reply import recognizes, source_current

        if arguments.get("name") != "gmail.reply" and "gmail_reply_source" not in arguments:
            return True
        rows = db.execute(
            "SELECT m.event_id,m.content FROM owner_action_links l JOIN messages m "
            "ON m.account_id=l.account_id AND m.event_id=l.event_id AND m.role='user' "
            "WHERE l.account_id=? AND l.action_id=?",
            (account_id, task_id),
        ).fetchall()
        forms = [row for row in rows if recognizes(row["content"])]
        if not forms and "gmail_reply_source" not in arguments:
            return True
        marker = arguments.get("local_review")
        return (
            len(rows) == len(forms) == 1
            and type(marker) is dict
            and marker.get("event_id") == forms[0]["event_id"]
            and "messages_binding" not in arguments
            and source_current(
                db,
                account_id,
                forms[0]["event_id"],
                arguments.get("name"),
                arguments.get("arguments"),
                arguments.get("gmail_reply_source"),
                self.clock(),
                require_fresh=require_fresh,
            )
        )

    def calendar_offer_current(self, db, account_id, task_id, arguments, *, require_fresh=True):
        """No marker stripping or substitution of the exact saved availability provenance."""
        from .studio_calendar_offer import recognizes, source_current
        from . import calendar_offer_conversation as natural_offer

        if arguments.get("name") != "gmail.send" and "calendar_offer" not in arguments:
            return True
        sources = db.execute(
            "SELECT m.event_id,m.content FROM owner_action_links l JOIN messages m "
            "ON m.account_id=l.account_id AND m.event_id=l.event_id AND m.role='user' "
            "WHERE l.account_id=? AND l.action_id=?",
            (account_id, task_id),
        ).fetchall()

        proof = arguments.get("calendar_offer")
        from . import calendar_offer_text_continuity as text_offer

        text_metadata = type(proof) is dict and proof.get("version") == text_offer.VERSION
        if text_metadata:
            if (
                len(sources) != 1
                or "local_review" in arguments
                or "calendar_plan" in arguments
                or "calendar_entry" in arguments
            ):
                return False
            event_id = sources[0]["event_id"]
            parent_id = identity(account_id, "conversation", event_id)
            parent = db.execute(
                "SELECT c.args,c.result,a.parent FROM tasks a JOIN tasks c ON c.id=a.parent AND c.account_id=a.account_id "
                "WHERE a.id=? AND a.account_id=? AND c.id=? AND c.kind='conversation' AND c.state='verified'",
                (task_id, account_id, parent_id),
            ).fetchone()
            if parent is None:
                return False
            try:
                origin, result = json.loads(parent["args"]), json.loads(parent["result"])
            except (TypeError, ValueError):
                return False
            return (
                origin.get("calendar_offer_text_turn") is True
                and origin.get("event_id") == event_id
                and result.get("action") == task_id
                and event_id == proof.get("source_event_id")
                and arguments.get("approval_required") is True
                and arguments.get("messages_binding")
                == origin.get("messages_binding")
                == proof.get("binding")
                and text_offer.source_current(
                    db,
                    account_id,
                    event_id,
                    arguments.get("name"),
                    arguments.get("arguments"),
                    proof,
                    self.clock(),
                    require_fresh=require_fresh,
                )
            )
        # A generic action cannot drop the specialized text marker, including an address-only answer.
        if db.execute(
            "SELECT 1 FROM tasks a JOIN tasks c ON c.id=a.parent AND c.account_id=a.account_id "
            "WHERE a.id=? AND a.account_id=? AND c.kind='conversation' "
            "AND json_extract(c.args,'$.calendar_offer_text_turn')=1",
            (task_id, account_id),
        ).fetchone():
            return False
        natural_metadata = type(proof) is dict and proof.get("version") == natural_offer.VERSION

        def is_form(row):
            return (
                recognizes(row["content"])
                or natural_offer.recognizes(row["content"])
                or natural_offer.requires_clarification(row["content"])
                or (
                    natural_offer.answer_recognizes(row["content"])
                    and (
                        natural_metadata
                        or natural_offer.answer_lane(
                            db, account_id, row["event_id"], self.clock(), require_fresh=False
                        )
                    )
                )
            )

        forms = [row for row in sources if is_form(row)]
        marker = arguments.get("local_review")
        proof_current = natural_offer.source_current if natural_metadata else source_current
        if not forms and "calendar_offer" not in arguments:
            if type(marker) is dict and type(marker.get("event_id")) is str:
                source = db.execute(
                    "SELECT event_id,content FROM messages WHERE account_id=? AND event_id=? AND role='user'",
                    (account_id, marker["event_id"]),
                ).fetchone()
                if source is not None and is_form(source):
                    return False
            return True
        return (
            len(forms) == 1
            and type(marker) is dict
            and marker.get("event_id") == forms[0]["event_id"]
            and arguments.get("approval_required") is True
            and "messages_binding" not in arguments
            and "calendar_plan" not in arguments
            and "calendar_entry" not in arguments
            and proof_current(
                db,
                account_id,
                marker["event_id"],
                arguments.get("name"),
                arguments.get("arguments"),
                arguments.get("calendar_offer"),
                self.clock(),
                require_fresh=require_fresh,
            )
        )

    @staticmethod
    def _owner_review_only(name, text):
        from .google import CAPABILITIES
        from .policy import explicit_review_only

        return CAPABILITIES.get(name, {}).get("mutation") is True and explicit_review_only(text)

    def _conversation_review_policy(
        self, db, account_id, name, arguments, source, *, confirmed_contact=False
    ):
        text = source.get("text")
        if self._owner_review_only(name, text):
            return "owner-review-only-v1"
        if name not in {"gmail.send", "gmail.reply"}:
            return None
        from .policy import owner_names_mail_destination

        original = db.execute(
            "SELECT content FROM messages WHERE account_id=? AND event_id=? AND role='user'",
            (account_id, source.get("event_id")),
        ).fetchone()
        # A reply also depends on the identity of the source message, which
        # cannot be proved by a recipient address in the owner's text.
        if (
            name == "gmail.send"
            and original is not None
            and original[0] == text
            and (confirmed_contact or owner_names_mail_destination(original[0], arguments.get("to")))
        ):
            return None
        return "owner-mail-destination-v1"

    def review_required(self, task):
        """Recheck old queued writes against their persisted owner conversation."""
        from .contacts import short_contact

        if task["args"].get("approval_required") or short_contact(task["args"].get("mail_contact")):
            return True
        with self.db() as db:
            source = db.execute(
                "SELECT parent.args FROM tasks action JOIN tasks parent ON parent.id=action.parent "
                "AND parent.account_id=action.account_id WHERE action.id=? AND action.account_id=? "
                "AND parent.kind='conversation'",
                (task["id"], task["account_id"]),
            ).fetchone()
            return (
                source is not None
                and self._conversation_review_policy(
                    db,
                    task["account_id"],
                    task["args"]["name"],
                    task["args"]["arguments"],
                    json.loads(source[0]),
                    confirmed_contact="mail_contact" in task["args"],
                )
                is not None
            )

    def propose(
        self,
        task,
        name,
        args,
        allowed,
        *,
        revision_id=None,
        calendar_plan=None,
        source_current=None,
        mail_contact=None,
        require_review=False,
        mail_repair=False,
        canvas_revision=None,
        external_read=None,
        calendar_offer=None,
    ):
        """Commit the exact action, review text and conversation result as one transaction."""
        if name in {"tasks.task.reschedule", "tasks.task.complete", "calendar.cancel"}:
            return False
        spec = BY_OPERATION.get(name)
        if spec is not None and spec.metadata_retention == "transient-only":
            return False
        if len(name + encode(args)) > 1000:
            raise ValueError("action-too-long-for-sms-review")
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            active = db.execute(
                "SELECT t.args FROM tasks t JOIN accounts a ON a.id=t.account_id WHERE t.id=? AND t.lease=? "
                "AND t.state='running' AND t.lease_until>? AND t.epoch=a.epoch AND a.enabled=1",
                (task["id"], task["lease"], self.clock()),
            ).fetchone()
            if not active or (source_current is not None and not source_current()):
                return False
            canvas_binding = ({"canvas_revision": canvas_revision} if canvas_revision is not None else {}) | (
                {"external_read": external_read} if external_read is not None else {}
            )
            self._bind_read_admission(db, task["account_id"], name, canvas_binding)
            if not self.canvas_action_current(db, task["account_id"], {"name": name, **canvas_binding}):
                return False
            from .contacts import bind, bind_answer, short_contact
            from .google import validate_mail_destination

            source = json.loads(active[0])
            from .studio_calendar_reschedule import recognizes as selected_reschedule

            from .studio_calendar_reminder import recognizes as selected_reminder

            from .gmail_calendar_event import recognizes as gmail_calendar_request
            from .gmail_followup_reminder import recognizes as gmail_reminder_request

            from .studio_calendar_cancel import recognizes as selected_cancel, recognizes_recheck as cancel_check

            if selected_reschedule(source.get("text")) or selected_reminder(source.get("text")) or gmail_reminder_request(source.get("text")) or gmail_calendar_request(source.get("text")) or source.get("text", "").startswith(("Review saved local email draft from exact form ","Replace scheduled local reminder from exact form ","Create Calendar event for selected Google task from exact form ","Create Google task for selected Calendar event from exact form ","Create local reminder for selected Google task from exact form ")) or selected_cancel(source.get("text")) or cancel_check(source.get("text")):
                return False
            from .studio_combined_day_plan import recognizes as day_plan_request

            if day_plan_request(source.get("text")):
                return False
            from .studio_gmail_reply import recognizes as reply_form

            if reply_form(source.get("text")):
                return False
            from .studio_calendar_offer import recognizes as offer_form
            from .calendar_offer_conversation import (
                recognizes as natural_offer,
                requires_clarification as natural_offer_clarification,
            )

            from . import calendar_offer_text_continuity as text_offer

            explicit_offer = (
                offer_form(source.get("text"))
                or natural_offer(source.get("text"))
                or natural_offer_clarification(source.get("text"))
                or source.get("calendar_offer_text_turn") is True
            )
            if explicit_offer or calendar_offer is not None:
                from .studio_calendar_offer import unresolved_same

                if not (
                    type(calendar_offer) is dict
                    and calendar_offer.get("version") == text_offer.VERSION
                    and source.get("calendar_offer_text_turn") is True
                    and not offer_form(source.get("text"))
                    and not natural_offer_clarification(source.get("text"))
                    and require_review is True
                    and revision_id is None
                    and calendar_plan is None
                    and mail_contact is None
                    and not mail_repair
                    and canvas_revision is None
                    and external_read is None
                    and "mail_recipient_answer" not in source
                    and source.get("messages_binding") == calendar_offer.get("binding")
                    and text_offer.source_current(
                        db, task["account_id"], source["event_id"], name, args, calendar_offer, self.clock()
                    )
                    and not unresolved_same(db, task["account_id"], args)
                ):
                    return False
            mail_literal = self._mail_literal(
                db,
                task["account_id"],
                source["event_id"],
                name,
                args,
                repaired=mail_repair,
                revision_id=revision_id,
            )
            answer = "mail_recipient_answer" in source
            contact = (
                {}
                if calendar_offer is not None
                else (
                    bind_answer(db, task["account_id"], source, name, args, self.clock())
                    if answer
                    else (
                        {}
                        if _has_recipient_revision(mail_literal)
                        else bind(
                            db,
                            task["account_id"],
                            source["event_id"],
                            name,
                            args,
                            mail_contact,
                            self.clock(),
                            revision_id=revision_id,
                        )
                    )
                )
            )
            validate_mail_destination(name, args)
            review_policy = self._conversation_review_policy(
                db,
                task["account_id"],
                name,
                args,
                source,
                confirmed_contact=bool(contact) and not short_contact(contact.get("mail_contact")),
            )
            self._calendar_proof(db, task["account_id"], task["args"]["event_id"], name, args, calendar_plan)
            if calendar_plan and "clock_question" in calendar_plan:
                review_policy = "calendar-clock-followup-v1"
            elif calendar_plan and "date_question" in calendar_plan:
                review_policy = "calendar-date-followup-v1"
            elif calendar_plan and "guest_question" in calendar_plan:
                review_policy = "calendar-guest-followup-v1"
            calendar_repair = calendar_plan and "original_source_digest" in calendar_plan
            if calendar_repair:
                review_policy = "calendar-before-proposal-repair-v1"
            from .presence import current_db

            if not current_db(db, task["account_id"], task["id"]):
                db.execute(
                    "UPDATE tasks SET state='cancelled',lease=NULL,error='company-context-changed' "
                    "WHERE id=? AND state='running' AND lease=?",
                    (task["id"], task["lease"]),
                )
                return False
            needs_review = bool(revision_id or review_policy or require_review or mail_repair or answer)
            review_format = (
                _native_review_format(db, task["account_id"], source, name, args)
                if (not allowed or needs_review) and source_current is not None
                else {}
            )
            action_id = self._enqueue(
                db,
                task["account_id"],
                "action",
                {
                    "name": name,
                    "arguments": args,
                    **canvas_binding,
                    **contact,
                    **mail_literal,
                    **review_format,
                    **({"approval_required": True} if needs_review else {}),
                    **({"review_policy": review_policy} if review_policy else {}),
                    **({"calendar_plan": calendar_plan} if calendar_plan is not None else {}),
                    **({"calendar_offer": calendar_offer} if calendar_offer is not None else {}),
                },
                task["id"],
                state="waiting" if allowed and not needs_review else "proposed",
                parent=task["id"],
                expires=calendar_offer["expires_at"] if calendar_offer is not None else None,
            )
            from .revisions import commit_replacement, link_action

            if revision_id:
                commit_replacement(db, task["account_id"], revision_id, action_id, name, args)
            link_action(db, task["account_id"], task["args"]["event_id"], action_id)
            saved = db.execute("SELECT args,state FROM tasks WHERE id=?", (action_id,)).fetchone()
            exact = json.loads(saved["args"])
            queued = saved["state"] != "proposed"
            preferences = json.loads(
                db.execute("SELECT preferences FROM accounts WHERE id=?", (task["account_id"],)).fetchone()[0]
            )
            reply = review_text(
                exact["name"],
                exact["arguments"],
                action_id,
                queued,
                preferences,
                review_destination=review_policy == "owner-mail-destination-v1",
                review_format=exact.get("review_format"),
            )
            db.execute(
                "UPDATE tasks SET state='verified',result=?,lease=NULL WHERE id=?",
                (encode({"reply": reply, "action": action_id}), task["id"]),
            )
            db.execute(
                "INSERT OR IGNORE INTO messages(account_id,event_id,role,content,created,journal_reply) "
                "VALUES(?,?,'assistant',?,?,?)",
                (task["account_id"], task["id"], reply, self.clock(), queued),
            )
            self._enqueue(
                db,
                task["account_id"],
                "sms",
                {
                    "body": reply,
                    **({"mail_repair_review": action_id} if mail_repair else {}),
                    **({"calendar_repair_review": action_id} if calendar_repair else {}),
                    **({"queued_action": action_id} if queued else {}),
                    **(
                        {
                            "calendar_review_action": action_id,
                            "calendar_review_digest": exact["calendar_plan"]["payload_digest"],
                        }
                        if exact.get("calendar_plan") is not None
                        else {}
                    ),
                },
                task["id"] + ":reply",
                parent=action_id
                if not queued
                and (
                    "messages_binding" in task["args"]
                    or db.execute(
                        "SELECT sms_provider FROM accounts WHERE id=?", (task["account_id"],)
                    ).fetchone()[0]
                    == "bandwidth"
                )
                else task["id"],
                review_action=action_id if not queued else None,
            )
            return True

    def task(self, task_id):
        with self.db() as db:
            row = db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        if row is None:
            raise ValueError("unknown-task")
        result = dict(row)
        for key in ("args", "result", "category"):
            result[key] = json.loads(result[key]) if result[key] is not None else None
        return result

    def claim(self, lease_seconds=120, *, action_slots=None, active_action_accounts=(), route_scope=None):
        """A managed connector job shares its account with ordinary text."""
        now = self.clock()
        scoped = route_scope is not None
        if scoped and (
            type(route_scope) is not tuple
            or len(route_scope) != 2
            or any(type(value) is not str or not value for value in route_scope)
        ):
            raise ValueError("invalid-worker-route-scope")
        scope = (
            " AND account_id=:scope_account AND COALESCE(approval_binding,json_extract(args,'$.messages_binding'))=:scope_binding"
            if scoped
            else ""
        )
        scope_params = {"scope_account": route_scope[0], "scope_binding": route_scope[1]} if scoped else {}
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            telegram_routes = (
                db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='telegram_cursors'"
                ).fetchone()
                is not None
            )

            def other_route(alias):
                return (
                    f" AND NOT EXISTS(SELECT 1 FROM telegram_cursors tc WHERE tc.account_id={alias}.account_id "
                    f"AND tc.binding=COALESCE({alias}.approval_binding,json_extract({alias}.args,'$.messages_binding'))) "
                    if telegram_routes and not scoped
                    else ""
                )

            expired = db.execute(
                "UPDATE tasks SET state=CASE WHEN stage='issuing' AND rcs_submit_phase='reserved' THEN 'failed' "
                "WHEN stage='issuing' THEN 'uncertain' WHEN json_extract(args,'$.name') IN ('tasks.task.reschedule','tasks.task.complete') THEN 'failed' WHEN attempts>=3 THEN 'failed' ELSE 'waiting' END,"
                "error=CASE WHEN stage='issuing' AND rcs_submit_phase='reserved' THEN 'rcs-request-not-started' "
                "ELSE 'worker-interrupted' END,lease=NULL "
                "WHERE state='running' AND lease_until<=:now"
                + scope
                + " RETURNING id,account_id,kind,stage,attempts,json_extract(args,'$.messages_binding') AS binding",
                {"now": now, **scope_params},
            ).fetchall()
            for task in expired:
                if task["kind"] != "sms" or task["stage"] != "issuing":
                    continue
                known_telegram = (
                    telegram_routes
                    and task["binding"] is not None
                    and db.execute(
                        "SELECT 1 FROM telegram_cursors WHERE account_id=? AND binding=?",
                        (task["account_id"], task["binding"]),
                    ).fetchone()
                    is not None
                )
                if scoped or known_telegram:
                    from .telegram_channel import recover_accepted_send

                    recover_accepted_send(
                        db, task["account_id"], task["id"], route_scope[1] if scoped else task["binding"], now
                    )
                else:
                    self._recover_bandwidth_submission(db, task["account_id"], task["id"], task["attempts"])
            for task in db.execute(
                "SELECT account_id,id FROM tasks WHERE kind='sms' AND state='uncertain' "
                "AND rcs_submit_phase='authorized' AND lease_until<=:now" + scope,
                {"now": now, **scope_params},
            ).fetchall():
                self._settle_rcs_submission(db, task["account_id"], task["id"])
            db.execute(
                "UPDATE tasks SET state='failed',error='expired' WHERE state IN ('waiting','proposed') AND expires<=:now"
                + scope,
                {"now": now, **scope_params},
            )
            lead_schedule = (
                "AND NOT EXISTS(SELECT 1 FROM lead_actions l WHERE l.task_id=t.id "
                "AND l.account_id=t.account_id AND l.due>:now) "
                if _has_lead_actions(db)
                else ""
            )
            connector_task = (
                "({task}.kind IN ('action','google_recheck') OR ({task}.kind='conversation' "
                "AND json_type({task}.args,'$.recheck_target') IS 'text'))"
            )
            candidate = connector_task.format(task="t")
            running = connector_task.format(task="r")
            text_lane = f"(t.kind IN ('conversation','sms') AND NOT {candidate})"
            row = db.execute(
                f"SELECT t.id,t.kind,t.account_id,t.epoch,t.attempts,a.epoch AS live_epoch,{candidate} AS connector_lane "
                "FROM tasks t JOIN accounts a ON a.id=t.account_id "
                "WHERE t.state='waiting' AND t.due<=:now AND a.enabled=1 AND a.sms_provider!='local' "
                "AND json_type(t.args,'$.local_review') IS NULL "
                "AND (t.kind!='action' OR (json_extract(t.args,'$.name') IS NOT 'tasks.task.create' "
                "AND json_extract(t.args,'$.name') IS NOT 'microsoft.todo.task.create' "
                "AND json_extract(t.args,'$.name') IS NOT 'tasks.task.reschedule' AND json_extract(t.args,'$.name') IS NOT 'tasks.task.complete')) "
                + (
                    "AND t.account_id=:scope_account AND COALESCE(t.approval_binding,json_extract(t.args,'$.messages_binding'))=:scope_binding "
                    if scoped
                    else ""
                )
                + other_route("t")
                + lead_schedule
                + f"AND (:allow_actions OR NOT {candidate}) "
                f"AND ({text_lane} OR t.account_id NOT IN (SELECT value FROM json_each(:active))) "
                "AND NOT EXISTS(SELECT 1 FROM revision_holds h WHERE h.target_id=t.id) "
                "AND NOT EXISTS(SELECT 1 FROM revision_holds h WHERE h.target_id=t.sms_review_action) "
                "AND NOT EXISTS(SELECT 1 FROM home_drafts d LEFT JOIN company_state s ON s.account_id=d.account_id "
                "WHERE d.account_id=t.account_id AND d.review_id=t.id AND s.link IS NOT 'online') "
                "AND NOT EXISTS(SELECT 1 FROM tasks r WHERE r.account_id=t.account_id AND r.state='running' "
                f"AND NOT (:parallel AND {running} AND {text_lane})) "
                "AND (t.sms_previous IS NULL OR EXISTS(SELECT 1 FROM tasks p WHERE p.id=t.sms_previous "
                "AND p.account_id=t.account_id AND p.state IN ('submitted','delivered'))) "
                "ORDER BY t.due,t.created,t.rowid LIMIT 1",
                {
                    "now": now,
                    "allow_actions": action_slots is None or action_slots > 0,
                    "active": encode(active_action_accounts),
                    "parallel": action_slots is not None,
                    **scope_params,
                },
            ).fetchone()
            if row is None:
                return None
            task_id = row["id"]
            if row["kind"] == "action" and row["attempts"] == 0 and row["epoch"] == row["live_epoch"]:
                notice = db.execute(
                    "SELECT id FROM tasks WHERE account_id=:account AND epoch=:epoch AND kind='sms' "
                    "AND state='waiting' AND due<=:now AND expires>:now AND attempts=0 AND sms_previous IS NULL "
                    "AND COALESCE(json_extract(args,'$.queued_action'),json_extract(args,'$.approval_for'))=:action "
                    + scope
                    + other_route("tasks")
                    + " "
                    "ORDER BY due,created,rowid LIMIT 1",
                    {
                        "account": row["account_id"],
                        "epoch": row["epoch"],
                        "now": now,
                        "action": task_id,
                        **scope_params,
                    },
                ).fetchone()
                if notice:
                    task_id = notice["id"]
            if row["kind"] == "google_recheck":
                # A read-only job can recover its lease within the request window.
                lease_seconds = min(lease_seconds, GOOGLE_RECHECK_LEASE)
            db.execute(
                "UPDATE tasks SET state='running',attempts=attempts+1,lease=?,lease_until=? WHERE id=?",
                (secrets.token_hex(16), now + lease_seconds, task_id),
            )
        task = self.task(task_id)
        if action_slots is not None and task_id == row["id"] and row["connector_lane"]:
            task["connector_lane"] = True
        return task

    def defer_telegram_pacing(self, task, binding, due):
        """No provider POST or used attempt when the documented chat pacing applies."""
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            changed = db.execute(
                "UPDATE tasks SET state='waiting',due=?,error='telegram-pacing-deferred',lease=NULL,lease_until=NULL,"
                "attempts=MAX(0,attempts-1) WHERE id=? AND account_id=? AND lease=? AND state='running' "
                "AND stage='ready' AND kind='sms' AND json_extract(args,'$.messages_binding')=? "
                "AND epoch=(SELECT epoch FROM accounts WHERE id=? AND enabled=1)",
                (due, task["id"], task["account_id"], task["lease"], binding, task["account_id"]),
            ).rowcount
            return bool(changed)

    def claim_status_for(self, action, lease_seconds=120):
        """Claim one bound status request or reply while this exact action owns its lease."""
        now = self.clock()
        selection = (
            "SELECT t.id FROM tasks t JOIN tasks work ON work.id=? AND work.account_id=t.account_id "
            "JOIN accounts a ON a.id=t.account_id "
            "WHERE a.enabled=1 AND a.epoch=t.epoch AND work.epoch=t.epoch "
            "AND work.kind='action' AND work.state='running' AND work.lease=? "
            "AND work.lease_until>? AND work.expires>? "
            "AND t.state='waiting' AND t.due<=? AND t.expires>? "
            "AND json_extract(t.args,'$.status_target')=work.id "
            "AND (t.kind='conversation' OR (t.kind='sms' "
            "AND json_extract(t.args,'$.status_reply_digest') IS NOT NULL)) "
            "AND NOT EXISTS(SELECT 1 FROM company_turns c WHERE c.account_id=t.account_id AND c.event_id=t.id) "
            "AND NOT EXISTS(SELECT 1 FROM tasks r WHERE r.account_id=t.account_id "
            "AND r.id!=work.id AND r.state='running') "
            "AND (t.sms_previous IS NULL OR EXISTS(SELECT 1 FROM tasks p WHERE p.id=t.sms_previous "
            "AND p.account_id=t.account_id AND p.state IN ('submitted','delivered'))) "
        )
        conditions = (action["id"], action["lease"], now, now, now, now)
        try:
            with self.db(timeout=0.05) as db:
                if db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='telegram_cursors'"
                ).fetchone():
                    selection += "AND NOT EXISTS(SELECT 1 FROM telegram_cursors tc WHERE tc.account_id=t.account_id AND tc.binding=COALESCE(t.approval_binding,json_extract(t.args,'$.messages_binding'))) "
                selection += "ORDER BY t.due,t.created,t.rowid LIMIT 1"
                if db.execute(selection, conditions).fetchone() is None:
                    return None  # Poll without reserving a write lock.
                row = db.execute(
                    "UPDATE tasks SET state='running',attempts=attempts+1,lease=?,lease_until=? "
                    f"WHERE id=({selection}) RETURNING id",
                    (secrets.token_hex(16), now + lease_seconds, *conditions),
                ).fetchone()
        except sqlite3.OperationalError as error:
            code = getattr(error, "sqlite_errorcode", 0)
            if code & 255 not in {sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED}:
                raise
            return None
        return self.task(row["id"]) if row else None

    def current(self, task, *, _db=None):
        with self.db() if _db is None else nullcontext(_db) as db:
            from .privacy import blocked

            if blocked(db, task["account_id"], task["id"]):
                return False
            from .presence import current_db, home_review_online

            if task["kind"] == "conversation" and not current_db(db, task["account_id"], task["id"]):
                return False
            if task["kind"] == "action":
                from .calendar_plan import invitees_current
                from .contacts import current as contact_current
                from .local_review import dispatch_approved

                if (
                    ("local_review" in task["args"] and not dispatch_approved(db, task, self.clock()))
                    or not self.canvas_action_current(db, task["account_id"], task["args"])
                    or not self.canvas_source_current(db, task["account_id"], task["id"], task["args"])
                    or self._google_change_blocks(db, task["account_id"], task["args"].get("name"))
                    or not home_review_online(db, task["account_id"], task["id"])
                    or not contact_current(db, task["account_id"], task["args"], self.clock())
                    or not invitees_current(db, task["account_id"], task["id"], task["args"])
                    or not self._mail_literal_valid(db, task["account_id"], task["id"], task["args"])
                    or not self.calendar_entry_current(db, task["account_id"], task["id"], task["args"])
                    or not self.calendar_offer_current(db, task["account_id"], task["id"], task["args"])
                    or not self.gmail_reply_source_current(db, task["account_id"], task["id"], task["args"])
                    or not self.combined_day_plan_current(db, task["account_id"], task["id"], task["args"])
                    or not self.calendar_reschedule_source_current(
                        db, task["account_id"], task["id"], task["args"]
                    )
                    or not self.calendar_reminder_source_current(db, task["account_id"], task["id"], task["args"])
                    or not self.briefing_now_source_current(db,task["account_id"],task["id"],task["args"])
                    or not self.lead_send_source_current(db,task["account_id"],task["id"],task["args"])
                    or not self.draft_send_source_current(db,task["account_id"],task["id"],task["args"])
                    or not self.reminder_replace_source_current(db, task["account_id"], task["id"], task["args"])
                    or not self.task_reminder_source_current(db,task["account_id"],task["id"],task["args"])
                    or not self.task_calendar_source_current(db, task["account_id"], task["id"], task["args"])
                    or not self.calendar_task_source_current(db, task["account_id"], task["id"], task["args"])
                    or not self.gmail_calendar_source_current(db, task["account_id"], task["id"], task["args"])
                    or not self.gmail_reminder_source_current(db, task["account_id"], task["id"], task["args"])
                    or not self.calendar_cancel_source_current(db, task["account_id"], task["id"], task["args"])
                ):
                    return False
            row = db.execute(
                "SELECT t.args,t.approved_until,t.approval_binding,t.action_digest,t.epoch,"
                "json_extract(t.args,'$.mail_repair_review') AS mail_repair_review,"
                "json_extract(t.args,'$.calendar_repair_review') AS calendar_repair_review "
                "FROM tasks t JOIN accounts a ON a.id=t.account_id "
                "WHERE t.id=? AND t.account_id=? AND t.kind=? AND t.lease=? AND t.state='running' "
                "AND t.lease_until>? AND a.enabled=1 AND t.epoch=a.epoch "
                "AND NOT EXISTS(SELECT 1 FROM revision_holds h WHERE h.target_id=t.id) "
                "AND (t.kind!='action' OR NOT EXISTS(SELECT 1 FROM activity c WHERE c.account_id=t.account_id "
                "AND c.task_id=t.id AND c.event='cancellation-requested'))",
                (task["id"], task["account_id"], task["kind"], task["lease"], self.clock()),
            ).fetchone()
            if row is None:
                return False
            if task["kind"] == "sms":
                arguments = json.loads(row["args"])
                if not _handoff_question_current(db, task["account_id"], arguments, self.clock()):
                    return False
                return self._repair_review_current(db, task["account_id"], row)
            if task["kind"] != "action":
                return True
            digest = _action_digest(task["account_id"], task["id"], task["args"])
            return (
                row["approved_until"] == task["approved_until"]
                and row["approval_binding"] == task.get("approval_binding")
                and row["action_digest"] == task.get("action_digest")
                and (row["approved_until"] is None or row["action_digest"] is not None)
                and row["action_digest"] in (None, digest)
                and _action_digest(task["account_id"], task["id"], json.loads(row["args"])) == digest
            )

    def defer_reasoning(self, task, *, notify=True):
        """Keep current conversation queued without spending retry/model allowance."""
        from .presence import current_db

        now = self.clock()
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if not current_db(db, task["account_id"], task["id"]):
                return False
            changed = db.execute(
                "UPDATE tasks SET state='waiting',due=?,lease=NULL,lease_until=NULL,attempts=MAX(0,attempts-1) "
                "WHERE id=? AND kind='conversation' AND state='running' AND lease=? AND lease_until>? AND expires>? "
                "AND epoch=(SELECT epoch FROM accounts WHERE id=? AND enabled=1)",
                (now + 5, task["id"], task["lease"], now, now, task["account_id"]),
            ).rowcount
            if not changed:
                return False
            if notify:
                self._model_wait_notice(
                    db, task, "Your request is queued while the local model starts.", "model-wait"
                )
            return True

    def _model_wait_notice(self, db, task, body, kind):
        self._enqueue(
            db,
            task["account_id"],
            "sms",
            {"body": body, "waiting_for_model": task["id"]},
            task["id"] + ":" + kind,
            parent=task["id"],
            expires=task["expires"],
        )

    def queue_reasoning_retry(self, task, retry_at):
        """Record a retry and its route-bound notice together."""
        from .profiles import render_event

        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if not self.finish(
                task, "waiting", error="reasoning-deadline-exceeded", retry_at=retry_at, _db=db
            ):
                return False
            preferences = db.execute(
                "SELECT preferences FROM accounts WHERE id=?", (task["account_id"],)
            ).fetchone()[0]
            body = render_event("model_retry_queued", preferences=json.loads(preferences))
            self._model_wait_notice(db, task, body, "model-retry")
            return True

    def reasoning_retry_current(self, task, window):
        """Read the last actual deadline, independent of repeated native-slot polls."""
        with self.read_db() as db:
            row = db.execute(
                "SELECT created FROM activity WHERE account_id=? AND task_id=? AND event='waiting' "
                "AND json_extract(detail,'$.error')='reasoning-deadline-exceeded' ORDER BY id DESC LIMIT 1",
                (task["account_id"], task["id"]),
            ).fetchone()
        return row is not None and 0 <= self.clock() - row[0] < window

    def require_action_deadline(self, task, *, _db=None, after_reservation=False):
        """Check the saved task cutoff before the action enters transport."""
        from .contracts import ProviderError

        connection = (
            self.read_db(timeout=0 if after_reservation else None) if _db is None else nullcontext(_db)
        )
        try:
            with connection as db:
                row = db.execute(
                    "SELECT t.expires,t.lease_until FROM tasks t JOIN accounts a ON a.id=t.account_id "
                    "WHERE t.id=? AND t.account_id=? AND t.kind='action' AND t.state='running' AND t.lease=? "
                    "AND a.enabled=1 AND a.epoch=t.epoch AND t.epoch=?",
                    (task["id"], task["account_id"], task["lease"], task["epoch"]),
                ).fetchone()
                now = self.clock()
                if row is None or row["lease_until"] is None or row["lease_until"] <= now:
                    raise ProviderError("permission-expired")
                if row["expires"] <= now:
                    raise ProviderError(ACTION_EXPIRED_BEFORE_DISPATCH if after_reservation else "expired")
        except sqlite3.OperationalError:
            raise ProviderError("action-deadline-unavailable") from None

    def mark_issuing(self, task):
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if not self.current(task, _db=db):
                return False
            if task["kind"] == "action":
                self.require_action_deadline(task, _db=db)
            return bool(db.execute("UPDATE tasks SET stage='issuing' WHERE id=?", (task["id"],)).rowcount)

    def work_notice_current(self, db, task):
        account_id, args = task["account_id"], task["args"]
        if "google_recheck_wait" in args:
            from .work_status import recheck_wait_current

            return recheck_wait_current(self, db, task)
        if refresh := args.get("calendar_refresh_job"):
            return (
                db.execute(
                    "SELECT 1 FROM tasks j JOIN revision_focus f ON f.account_id=j.account_id "
                    "AND f.revision_id=json_extract(j.args,'$.revision_id') "
                    "WHERE j.id=? AND j.account_id=? AND j.epoch=? AND j.kind='revision_reconcile' "
                    "AND json_extract(j.args,'$.calendar_refresh')=1 "
                    "AND json_extract(j.args,'$.messages_binding') IS ? "
                    "AND j.state IN ('waiting','running') AND j.expires>?",
                    (refresh, account_id, task["epoch"], args.get("messages_binding"), self.clock()),
                ).fetchone()
                is not None
            )
        approval_for = args.get("approval_for")
        if not approval_for and args.get("body") in LEGACY_APPROVAL_NOTICES:
            parent = db.execute(
                "SELECT json_extract(args,'$.text') FROM tasks WHERE id=? AND account_id=? "
                "AND kind='conversation' AND state='verified'",
                (task["parent"], account_id),
            ).fetchone()
            if parent and isinstance(parent[0], str):
                command = re.fullmatch(r"(?i)approve\s+([a-f0-9]{32})", parent[0].strip())
                if command:
                    approval_for = command[1]
        notice_for = approval_for or args.get("queued_action")
        if not notice_for:
            return True
        from .calendar_plan import invitees_current
        from .contacts import current as contact_current
        from .privacy import blocked
        from .revisions import held

        now = self.clock()
        pending = db.execute(
            "SELECT approved_until,args,action_digest,due FROM tasks WHERE id=? AND account_id=? AND epoch=? "
            "AND kind='action' AND state='waiting' AND attempts=0 AND expires>?",
            (notice_for, account_id, task["epoch"], now),
        ).fetchone()
        if (
            pending is None
            or (
                approval_for
                and (
                    pending["action_digest"] is None
                    or not (
                        pending["approved_until"] and pending["approved_until"] > max(now, pending["due"])
                    )
                )
            )
            or blocked(db, account_id, notice_for)
            or held(db, notice_for)
        ):
            return False
        action = json.loads(pending["args"])
        return (
            pending["action_digest"] in (None, _action_digest(account_id, notice_for, action))
            and contact_current(db, account_id, action, now)
            and invitees_current(db, account_id, notice_for, action)
            and (
                bool(approval_for) or self.permitted(account_id, action["name"], action["arguments"], _db=db)
            )
        )

    def review_notice_problem(self, db, task, review_action):
        if review_action is None:
            review_action = _legacy_review_action(db, task)
        if review_action is None:
            return None
        from .calendar_plan import invitees_current
        from .contacts import current as contact_current
        from .privacy import blocked
        from .revisions import held

        account_id = task["account_id"]
        now = self.clock()
        proposal = db.execute(
            "SELECT args,action_digest FROM tasks WHERE id=? AND account_id=? AND epoch=? "
            "AND kind='action' AND state='proposed' AND expires>?",
            (review_action, account_id, task["epoch"], now),
        ).fetchone()
        if proposal is None or blocked(db, account_id, review_action):
            return "work-notice-stale"
        args = json.loads(proposal["args"])
        if proposal["action_digest"] not in (None, _action_digest(account_id, review_action, args)):
            return "work-notice-stale"
        if "review_format" in args and _native_review_matches(db, account_id, review_action, args) is None:
            return "work-notice-stale"
        if _has_recipient_revision(args) and not self._mail_literal_valid(
            db, account_id, review_action, args
        ):
            return "work-notice-stale"
        if not contact_current(db, account_id, args, now):
            return REVIEW_CONTACT_STALE
        if not invitees_current(db, account_id, review_action, args):
            return "work-notice-stale"
        return "review-held-for-correction" if held(db, review_action) else None

    def prepare_sms(
        self,
        task,
        *,
        source_current=None,
        source_owner=None,
        native_message_id=None,
        imessage_native_required=False,
        require_rcs_submission=False,
        require_bandwidth_request=False,
        check_reply=None,
    ):
        """Atomic dispatch boundary shared with inbound contact-control transactions."""
        from .policy import contact_decision

        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT a.preferences,a.sms_provider,a.provider_account,a.provisioned,a.timezone,a.owner,"
                "t.sms_previous,t.stage,t.sms_review_action,t.expires,t.epoch,"
                "json_extract(t.args,'$.mail_repair_review') AS mail_repair_review,"
                "json_extract(t.args,'$.calendar_repair_review') AS calendar_repair_review,"
                "t.args AS live_args "
                "FROM tasks t JOIN accounts a ON a.id=t.account_id "
                "WHERE t.id=? AND t.lease=? AND t.state='running' AND t.lease_until>? "
                "AND a.enabled=1 AND a.epoch=t.epoch",
                (task["id"], task["lease"], self.clock()),
            ).fetchone()
            if (
                row is None
                or row["expires"] <= self.clock()
                or (source_owner is not None and row["owner"] != source_owner)
                or (source_current is not None and not source_current())
            ):
                return {"allowed": False, "reason": "contact-revoked", "next_at": None}
            handoff = task["args"].get("voice_handoff")
            if handoff and not row["provisioned"]:
                return {"allowed": False, "reason": "contact-revoked", "next_at": None}
            if not _handoff_question_current(
                db, task["account_id"], json.loads(row["live_args"]), self.clock()
            ):
                return {"allowed": False, "reason": "work-notice-stale", "next_at": None}
            from .privacy import blocked

            if blocked(db, task["account_id"], task["id"]):
                return {"allowed": False, "reason": "contact-revoked", "next_at": None}
            if not self._repair_review_current(db, task["account_id"], row):
                return {"allowed": False, "reason": "work-notice-stale", "next_at": None}
            if (
                task["args"].get("waiting_for_model")
                and not db.execute(
                    "SELECT 1 FROM tasks WHERE id=? AND account_id=? AND kind='conversation' AND state='waiting' AND expires>?",
                    (task["args"]["waiting_for_model"], task["account_id"], self.clock()),
                ).fetchone()
            ):
                return {"allowed": False, "reason": "contact-revoked", "next_at": None}
            if task["args"].get("company_checkin"):
                from .company_controls import dispatch_allowed

                if not dispatch_allowed(
                    db,
                    task["account_id"],
                    task["args"]["company_checkin"],
                    self.clock(),
                    json.loads(row[0]),
                    messages_binding=task["args"].get("messages_binding"),
                ):
                    return {"allowed": False, "reason": "contact-revoked", "next_at": None}
            from .presence import current_db, private_revision_turn, unbound_private_action

            account_id, parent = task["account_id"], task["parent"]
            if not current_db(db, account_id, task["id"]) or (
                parent
                and (
                    private_revision_turn(db, account_id, parent)
                    or unbound_private_action(db, account_id, parent)
                )
            ):
                return {"allowed": False, "reason": "contact-revoked", "next_at": None}
            if row["stage"] == "issuing":
                return {"allowed": False, "reason": "contact-revoked", "next_at": None}
            if parent:
                from .studio_briefing_time import occurrence_route_current

                if not occurrence_route_current(db, account_id, parent):
                    return {"allowed": False, "reason": "contact-revoked", "next_at": None}
                scheduled_binding = self.scheduled_message_binding(account_id, parent, _db=db)
                if scheduled_binding is not None and scheduled_binding != task["args"].get(
                    "messages_binding"
                ):
                    self._retire_unbound_schedule_reply(db, task, scheduled_binding, row["expires"])
                    return {"allowed": False, "reason": "scheduled-reply-retired", "next_at": None}
            review_problem = self.review_notice_problem(db, task, row["sms_review_action"])
            if review_problem is not None:
                return {
                    "allowed": False,
                    "reason": review_problem,
                    "next_at": self.clock() + 300 if review_problem == "review-held-for-correction" else None,
                }
            if not self.work_notice_current(db, task):
                return {"allowed": False, "reason": "work-notice-stale", "next_at": None}
            preferences = json.loads(row["preferences"])
            decision = contact_decision(
                preferences,
                self.clock(),
                channel="sms",
                urgency=task["urgency"],
                category=task["category"],
            )
            if handoff and not decision["allowed"]:
                return {"allowed": False, "reason": "contact-revoked", "next_at": None}
            if decision["allowed"]:
                if check_reply is not None:
                    check_reply(db)
                if self._retire_stale_briefing(db, task, preferences):
                    return {"allowed": False, "reason": "briefing-reply-retired", "next_at": None}
                if row["sms_previous"]:
                    previous = db.execute(
                        "SELECT state FROM tasks WHERE id=? AND account_id=?",
                        (row["sms_previous"], task["account_id"]),
                    ).fetchone()
                    if not previous or previous[0] not in {"submitted", "delivered"}:
                        return {"allowed": False, "reason": "sms-previous-part-pending", "next_at": None}
                if self._retire_stale_status(db, task, row):
                    return {"allowed": False, "reason": "status-reply-retired", "next_at": None}
                if row["sms_provider"] == "bandwidth" and "messages_binding" not in task["args"]:
                    from .contracts import ProviderError

                    if not fits_trial_sms(task["args"].get("body")):
                        raise ProviderError("bandwidth-invalid-submission")
                    now = self.clock()
                    resume_at = self._bandwidth_retry_at(db, task["account_id"], now)
                    for window, limit in ((60, 6), (86400, 200)):
                        attempts = db.execute(
                            "SELECT u.created FROM usage u JOIN accounts a ON a.id=u.account_id "
                            "WHERE a.provider_account=? AND a.sms_provider='bandwidth' "
                            "AND u.provider='bandwidth-attempt' AND u.created>? ORDER BY u.created",
                            (row["provider_account"], now - window),
                        ).fetchall()
                        if len(attempts) >= limit:
                            resume_at = max(resume_at, attempts[len(attempts) - limit][0] + window)
                    if resume_at > now:
                        # Waiting for quota is not a failed provider attempt.
                        db.execute("UPDATE tasks SET attempts=MAX(0,attempts-1) WHERE id=?", (task["id"],))
                        return {"allowed": False, "reason": "sms-provider-pacing", "next_at": resume_at}
                    db.execute(
                        "INSERT INTO usage(account_id,task_id,provider,units,unit,outcome,created) "
                        "VALUES(?,?,'bandwidth-attempt',1,'attempt','reserved',?)",
                        (task["account_id"], task["id"], now),
                    )
                    if require_bandwidth_request:
                        self._record_bandwidth_request(db, task, "request-reserved")
                db.execute(
                    "UPDATE tasks SET stage='issuing',native_message_id=?,imessage_native_required=?,"
                    "rcs_submit_phase=? WHERE id=?",
                    (
                        native_message_id,
                        int(imessage_native_required),
                        "reserved" if require_rcs_submission else None,
                        task["id"],
                    ),
                )
            return decision

    def _retire_unbound_schedule_reply(self, db, task, binding, expires):
        """Replace an unsent legacy reply without replaying a possible submission."""
        account_id, occurrence = task["account_id"], task["parent"]
        issued = db.execute(
            "SELECT 1 FROM tasks WHERE account_id=? AND parent=? AND kind='sms' "
            "AND (stage='issuing' OR state IN ('submitted','delivered','undelivered','uncertain')) LIMIT 1",
            (account_id, occurrence),
        ).fetchone()
        db.execute(
            "UPDATE tasks SET state='cancelled',lease=NULL,error='scheduled-reply-retired' "
            "WHERE account_id=? AND parent=? AND kind='sms' AND state IN ('waiting','running') AND stage='ready'",
            (account_id, occurrence),
        )
        saved = db.execute(
            "SELECT m.content FROM messages m JOIN tasks t ON t.id=m.event_id AND t.account_id=m.account_id "
            "WHERE m.account_id=? AND m.event_id=? AND m.role='assistant' AND t.state='verified'",
            (account_id, occurrence),
        ).fetchone()
        if not issued and saved and saved[0] and expires > self.clock():
            origin = {"account_id": account_id, "id": occurrence, "args": {"messages_binding": binding}}
            self._enqueue_reply(db, origin, saved[0], occurrence + ":bound-reply", expires=expires)

    def briefing_activity(self, db, account_id, at, *, event_ids=None):
        """Read only current, normal-context verified completions for this snapshot."""
        from .presence import private_action

        rows = db.execute(
            "SELECT a.id,a.task_id,a.created,json_extract(t.args,'$.name') AS operation "
            "FROM activity a JOIN tasks t ON t.id=a.task_id AND t.account_id=a.account_id "
            "JOIN accounts owner ON owner.id=t.account_id AND owner.epoch=t.epoch "
            "WHERE a.account_id=:account AND a.event='verified' AND a.created>:since AND a.created<=:at "
            "AND t.kind='action' AND t.state='verified' AND t.stage!='erased' AND json_extract(t.args,'$.name') IS NOT 'briefing.prepare' "
            "AND (:ids IS NULL OR a.id IN (SELECT value FROM json_each(:ids))) "
            "AND NOT EXISTS (SELECT 1 FROM privacy_items p WHERE p.account_id=t.account_id AND p.item_id=t.id) "
            "ORDER BY a.created DESC,a.id DESC",
            {
                "account": account_id,
                "since": at - 86400,
                "at": at,
                "ids": None if event_ids is None else encode(event_ids),
            },
        )
        activity = []
        for row in rows:
            if private_action(db, account_id, row["task_id"]):
                continue
            activity.append(
                {
                    "event_id": row["id"],
                    "status": "verified-complete",
                    "operation": row["operation"],
                    "completed_at": row["created"],
                }
            )
            if len(activity) == 101:
                break
        return activity

    def _retire_stale_briefing(self, db, task, preferences, *, before_post=False):
        """Require the saved briefing's sources and category selection to be current."""
        if task["parent"] is None:
            return False
        account_id, parent_id = task["account_id"], task["parent"]
        parent = db.execute(
            "SELECT t.state,t.result,m.content FROM tasks t LEFT JOIN messages m "
            "ON m.account_id=t.account_id AND m.event_id=t.id AND m.role='assistant' AND m.journal_reply=1 "
            "WHERE t.id=? AND t.account_id=? AND t.kind='briefing'",
            (parent_id, account_id),
        ).fetchone()
        if parent is None:
            return False
        result = json.loads(parent["result"] or "null")
        now = self.clock()
        if parent["state"] == "verified" and self.briefing_snapshot_current(
            db, account_id, result, preferences, now, reply=parent["content"]
        ):
            return False
        unsent = task["id"] if before_post else None
        db.execute(
            "UPDATE tasks SET state='cancelled',lease=NULL,error='briefing-no-longer-current',"
            "stage=CASE WHEN id=? THEN 'ready' ELSE stage END "
            "WHERE account_id=? AND parent=? AND kind='sms' AND state IN ('waiting','running') "
            "AND (stage!='issuing' OR id=?)",
            (unsent, account_id, parent_id, unsent),
        )
        if unsent is not None:
            self._release_bandwidth_reservation(db, account_id, unsent)
        db.execute(
            "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,'cancelled',?,?)",
            (account_id, task["id"], encode({"error": "briefing-no-longer-current"}), now),
        )
        return True

    def briefing_snapshot_current(self, db, account_id, result, preferences, now, *, reply):
        """Apply the same saved receipt boundary for sending and later recall."""
        from .policy import briefing_categories, briefing_time_current, render_briefing

        try:
            categories = briefing_categories(preferences.get("briefing_categories"))
        except ValueError:
            return False
        if not (
            isinstance(result, dict)
            and result.get("categories") == categories
            and briefing_time_current(result.get("generated_at"), now)
            and self._briefing_sources_current(db, account_id, result, preferences, categories, now)
        ):
            return False
        if "completed" not in categories:
            return True
        at = parse_provider_time(result["generated_at"])
        if at is None:
            return False
        # Older receipts have no event IDs. Check their entire saved text against
        # the permitted records at the original time before letting them out again.
        ids = result.get("completed_event_ids")
        if "completed_event_ids" in result and (
            not isinstance(ids, list) or len(ids) > 101 or any(type(item) is not int for item in ids)
        ):
            return False
        activity = self.briefing_activity(db, account_id, at, event_ids=ids)
        return (ids is None or ids == [item["event_id"] for item in activity]) and reply == render_briefing(
            result["sources"], activity, at, categories=categories
        )

    def _briefing_sources_current(self, db, account_id, result, preferences, categories, now):
        from .leads import briefing_source
        from .policy import briefing_time_current
        from .public_briefing import current as public_source_current, enabled_providers

        sources = result.get("sources")
        if not isinstance(sources, list) or len(sources) > 4:
            return False
        remaining = {"meetings", "business", "news", "markets"}.intersection(categories)
        for source in sources:
            category = source.get("category") if isinstance(source, dict) else None
            if not isinstance(category, str) or category not in remaining:
                return False
            remaining.remove(category)
            if category in {"news", "markets"}:
                if source.get("provider") not in enabled_providers(preferences, categories):
                    return False
                if not public_source_current(source, now):
                    return False
                continue
            if category == "business":
                if source != briefing_source(db, self, account_id, result["generated_at"]):
                    return False
                continue
            query = result.get("calendar_query")
            if not (
                source.get("provider") == "google"
                and source.get("calendar_id") == "primary"
                and source.get("status") == "ok"
                and briefing_time_current(source.get("retrieved_at"), now)
                and isinstance(query, dict)
                and query.get("calendar_id") == "primary"
                and set(query) == {"calendar_id", "time_min", "time_max"}
                and all(isinstance(value, str) for value in query.values())
                and self.permitted(account_id, "calendar.list", query, _db=db)
            ):
                return False
        return True

    def _retire_stale_status(self, db, task, row, *, before_post=False):
        """Requeue a fresh reply before first dispatch or retire a stale multipart suffix."""
        from .contracts import ProviderError
        from .work_status import BRIEFING_SCHEDULE_TARGET, is_briefing_schedule_query, is_overview, refresh

        if (
            task["parent"] is None
            or task["args"].get("waiting_for_model")
            or task["args"].get("queued_action")
            or task["args"].get("google_recheck_wait")
        ):
            return False
        account_id, parent_id = task["account_id"], task["parent"]
        parent = db.execute(
            "SELECT t.args,t.result,EXISTS(SELECT 1 FROM messages m WHERE m.account_id=t.account_id "
            "AND m.event_id=t.id AND m.role='assistant' AND m.journal_reply=1) AS journal_reply "
            "FROM tasks t WHERE t.id=? AND t.account_id=? AND t.kind='conversation' AND t.state='verified'",
            (parent_id, account_id),
        ).fetchone()
        digest = task["args"].get("status_reply_digest")
        if parent is None:
            action_reply = self._verified_action_reply(db, task, row, digest)
            if action_reply is None:
                return False
            action, reply, parts, digest = action_reply
            return self._replace_stale_status_reply(
                db, task, row, action, reply, digest, before_post=before_post, action_parts=parts
            )
        result = json.loads(parent["result"] or "null")
        result = result if isinstance(result, dict) else {}
        presentation = result.get("presentation")
        presentation = presentation if isinstance(presentation, dict) else {}
        status = presentation.get("work_status")
        origin = json.loads(parent["args"])
        overview = is_overview(origin.get("text"))
        if (
            status is None
            and digest is None
            and not overview
            and not (parent["journal_reply"] and "approval_for" not in presentation)
        ):
            return False
        if isinstance(status, dict) and (
            status.get("resolution") in {"ambiguous", "unavailable"}
            or (status.get("resolution") == "selection-changed" and "task_id" not in status)
        ):
            return False

        reply = None
        target = status.get("home_draft_id", status.get("task_id")) if isinstance(status, dict) else None
        schedule_status = (
            isinstance(status, dict)
            and status.get("status_target") == BRIEFING_SCHEDULE_TARGET
            and is_briefing_schedule_query(origin.get("text"))
        )
        if schedule_status:
            target = BRIEFING_SCHEDULE_TARGET
        if (
            (
                overview
                or schedule_status
                or (isinstance(target, str) and re.fullmatch(r"[a-f0-9]{32}", target))
            )
            and origin.get("event_id")
            and origin.get("messages_binding") == task["args"].get("messages_binding")
        ):
            account = {
                "id": account_id,
                "epoch": task["epoch"],
                "timezone": row["timezone"],
                "preferences": json.loads(row["preferences"]),
            }
            try:
                reply, _ = refresh(self, db, account, origin["event_id"], target, channel="sms")
            except ProviderError as error:
                if error.code != "work-status-context-changed":
                    raise
        if digest is None and isinstance(result.get("reply"), str):
            digest = _reply_digest(result["reply"])  # Queued by an older build.
        origin_task = {"account_id": account_id, "id": parent_id, "args": origin}
        return self._replace_stale_status_reply(
            db, task, row, origin_task, reply, digest, before_post=before_post
        )

    def _verified_action_reply(self, db, task, row, digest):
        """Recheck a connected result notice against its saved action and receipt."""
        from .presence import current_db
        from .profiles import effective_profile
        from .provider_time import parse_provider_time
        from .receipts import render_receipt
        from .revisions import receipt_matches

        if row["sms_review_action"] is not None:
            return None
        account_id, action_id = task["account_id"], task["parent"]
        verified = db.execute(
            "SELECT t.args,t.result,t.approval_binding,t.action_digest,t.state,m.content FROM tasks t "
            "LEFT JOIN messages m ON m.account_id=t.account_id AND m.event_id=t.id "
            "AND m.role='assistant' AND m.journal_reply=1 "
            "WHERE t.id=? AND t.account_id=? AND t.kind='action' AND t.epoch=? "
            "AND json_extract(t.args,'$.name') IN (SELECT value FROM json_each(?)) "
            "AND EXISTS(SELECT 1 FROM activity a WHERE a.task_id=t.id AND a.account_id=t.account_id "
            "AND a.event='verified')",
            (
                action_id,
                account_id,
                task["epoch"],
                encode(
                    sorted(
                        _GOOGLE_READ_NOTICES
                        | _EXTERNAL_READ_NOTICES
                        | {"gmail.send", "gmail.reply", "calendar.create", "calendar.update"}
                    )
                ),
            ),
        ).fetchone()
        replacement = any(
            task["args"].get(marker) is True
            for marker in ("action_outcome_notice", "reconciled_action_notice")
        )
        read_digest = task["args"].get("read_receipt_digest")
        if verified is None and not replacement and read_digest is None:
            return None
        parts = self._action_notice_parts(db, account_id, action_id)
        if task["id"] not in parts:
            return None
        part_ids = encode(parts)
        action = {"account_id": account_id, "id": action_id}
        missing = (action, None, part_ids, digest)
        if verified is None or verified["state"] != "verified" or not current_db(db, account_id, action_id):
            return missing
        try:
            args, receipt = json.loads(verified["args"]), json.loads(verified["result"] or "null")
            if read_digest is not None and _reply_digest(encode(receipt)) != read_digest:
                return missing
        except (TypeError, ValueError):
            return missing
        if (
            not isinstance(args, dict)
            or not isinstance(args.get("name"), str)
            or not isinstance(args.get("arguments"), dict)
            or verified["action_digest"] not in (None, _action_digest(account_id, action_id, args))
            or (verified["approval_binding"] or args.get("messages_binding"))
            != task["args"].get("messages_binding")
        ):
            return missing
        read = args["name"] in (_GOOGLE_READ_NOTICES | _EXTERNAL_READ_NOTICES)
        if args["name"] in _EXTERNAL_READ_NOTICES and not self.external_read_receipt_current(
            db, account_id, task["epoch"], args, receipt
        ):
            return missing
        received = parse_provider_time(receipt.get("retrieved_at")) if isinstance(receipt, dict) else None
        if (
            received is None
            or received > self.clock() + 1
            or (not read and not receipt_matches({"args": args}, receipt))
        ):
            receipt = None
        elif args["name"] in {"calendar.create", "calendar.update"} and self._calendar_notice_superseded(
            db, task, receipt["data"], received
        ):
            return missing
        reply = render_receipt(
            args["name"],
            receipt,
            args["arguments"],
            profile=effective_profile(json.loads(row["preferences"]), "sms"),
            timezone=row["timezone"],
        )
        if digest is None and isinstance(verified["content"], str):
            digest = _reply_digest(verified["content"])
        # An honest fallback already in the outbox is safe to deliver.
        # A stale confirmation must never be sent under the fallback's wording.
        # Older reads have no receipt digest. Their saved wording must still
        # match the read evidence before any part can leave.
        if (receipt is None or (read and read_digest is None)) and _reply_digest(reply) != digest:
            return missing
        action |= {"args": args, "approval_binding": verified["approval_binding"]}
        return action, reply, part_ids, digest

    def _action_notice_parts(self, db, account_id, action_id):
        # The original key is stable across older builds. The graph excludes the review itself.
        return [
            part[0]
            for part in db.execute(
                "WITH RECURSIVE parts(id) AS (SELECT :first UNION SELECT id FROM tasks "
                "WHERE kind='sms' AND account_id=:account AND parent=:action "
                "AND (json_extract(args,'$.action_outcome_notice')=1 "
                "OR json_extract(args,'$.reconciled_action_notice')=1) "
                "UNION SELECT t.id FROM tasks t JOIN parts p ON t.sms_previous=p.id "
                "WHERE t.kind='sms' AND t.account_id=:account AND t.parent=:action) SELECT id FROM parts",
                {
                    "first": identity(account_id, "sms", action_id + ":reply:0"),
                    "account": account_id,
                    "action": action_id,
                },
            )
        ]

    def retire_unsubmitted_action_notice(self, db, account_id, action_id):
        """An explicit outcome check owns its reply. Preserve anything already issued."""
        part_ids = encode(self._action_notice_parts(db, account_id, action_id))
        db.execute(
            "UPDATE tasks SET state='cancelled',lease=NULL,error='owner-rechecked-outcome' "
            "WHERE account_id=? AND parent=? AND kind='sms' AND state IN ('waiting','running') "
            "AND stage='ready' AND id IN (SELECT value FROM json_each(?))",
            (account_id, action_id, part_ids),
        )

    def _calendar_notice_superseded(self, db, notice, event, retrieved_at):
        """Find a newer verified version of the same event in this account's journal."""
        from .presence import current_db
        from .revisions import receipt_matches

        account_id, original = notice["account_id"], notice["parent"]
        rows = db.execute(
            "SELECT t.id,t.args,t.result,t.action_digest FROM tasks t "
            "WHERE t.id!=:original AND t.account_id=:account AND t.epoch=:epoch "
            "AND t.kind='action' AND t.state='verified' AND json_extract(t.args,'$.name')='calendar.update' "
            "AND json_extract(t.args,'$.arguments.event_id')=:event_id "
            "AND COALESCE(json_extract(t.args,'$.arguments.calendar_id'),'primary')=:calendar_id "
            "AND EXISTS (SELECT 1 FROM activity a WHERE a.account_id=t.account_id AND a.task_id=t.id "
            "AND a.event='verified')",
            {
                "original": original,
                "account": account_id,
                "epoch": notice["epoch"],
                "event_id": event["event_id"],
                "calendar_id": event["calendar_id"],
            },
        )
        now = self.clock()
        for row in rows:
            try:
                args, receipt = json.loads(row["args"]), json.loads(row["result"] or "null")
            except (TypeError, ValueError):
                continue
            if (
                not isinstance(args, dict)
                or args.get("name") != "calendar.update"
                or not isinstance(args.get("arguments"), dict)
                or row["action_digest"] not in (None, _action_digest(account_id, row["id"], args))
                or not isinstance(receipt, dict)
                or not receipt_matches({"args": args}, receipt)
            ):
                continue
            observed = parse_provider_time(receipt["retrieved_at"])
            data = receipt["data"]
            if (
                observed is not None
                and observed <= now + 1
                and data["etag"] != event["etag"]
                # An exact predecessor ETag establishes order when the clock cannot.
                and (observed > retrieved_at or args["arguments"].get("etag") == event["etag"])
                and current_db(db, account_id, row["id"])
            ):
                return True
        return False

    def _replace_stale_status_reply(
        self, db, task, row, origin, reply, digest, *, before_post, action_parts=None
    ):
        updated = _reply_digest(reply) if reply is not None else None
        if updated is not None and digest == updated and row["expires"] > self.clock():
            return False

        # The transport recheck runs before its first write. The current
        # reservation can still be retired as an unsent part.
        unsent_reservation = task["id"] if before_post else None
        account_id, parent_id = origin["account_id"], origin["id"]
        issued = db.execute(
            "SELECT 1 FROM tasks WHERE account_id=? AND parent=? AND kind='sms' "
            "AND id IS NOT ? "
            "AND (? IS NULL OR id IN (SELECT value FROM json_each(?))) "
            "AND json_extract(args,'$.waiting_for_model') IS NULL "
            "AND json_extract(args,'$.google_recheck_wait') IS NULL "
            "AND (stage='issuing' OR state IN ('submitted','delivered','undelivered','uncertain')) LIMIT 1",
            (account_id, parent_id, unsent_reservation, action_parts, action_parts),
        ).fetchone()
        replace = reply is not None and issued is None and row["expires"] > self.clock()
        reason = "status-replaced" if replace else "status-no-longer-current"
        db.execute(
            "UPDATE tasks SET state='cancelled',lease=NULL,error=?,stage=CASE WHEN id=? THEN 'ready' ELSE stage END "
            "WHERE account_id=? AND parent=? AND kind='sms' AND state IN ('waiting','running') "
            "AND (? IS NULL OR id IN (SELECT value FROM json_each(?))) "
            "AND (stage!='issuing' OR id=?) AND json_extract(args,'$.waiting_for_model') IS NULL "
            "AND json_extract(args,'$.google_recheck_wait') IS NULL",
            (
                reason,
                unsent_reservation,
                account_id,
                parent_id,
                action_parts,
                action_parts,
                unsent_reservation,
            ),
        )
        if before_post:
            self._release_bandwidth_reservation(db, account_id, unsent_reservation)
        db.execute(
            "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,'cancelled',?,?)",
            (account_id, task["id"], encode({"error": reason}), self.clock()),
        )
        if replace:
            metadata = {"status_reply_digest": updated}
            if action_parts is not None:
                metadata["action_outcome_notice"] = True
            if read_digest := task["args"].get("read_receipt_digest"):
                metadata["read_receipt_digest"] = read_digest
            self._enqueue_reply(
                db,
                origin,
                reply,
                task["id"] + ":refreshed",
                metadata=metadata,
                expires=row["expires"],
            )
        return True

    def finish(
        self,
        task,
        state,
        *,
        result=None,
        error=None,
        retry_at=None,
        reply=None,
        reply_expires=None,
        transient_audit=False,
        _db=None,
    ):
        spec = BY_OPERATION.get(task.get("args", {}).get("name")) if task.get("kind") == "action" else None
        if spec is not None and spec.metadata_retention == "transient-only":
            # Reject even an accidentally supplied raw result or a
            # count-bearing durable success reply at the final write boundary.
            if (state == "verified" and (reply is not None or transient_audit is not True)) or (
                state != "verified" and (result is not None or transient_audit is not False)
            ):
                return False
        elif transient_audit is not False:
            return False
        with self.db() if _db is None else nullcontext(_db) as db:
            if _db is None:
                db.execute("BEGIN IMMEDIATE")
            from .privacy import blocked

            if blocked(db, task["account_id"], task["id"]):
                return False
            from .presence import current_db

            if task["kind"] == "conversation":
                live = db.execute(
                    "SELECT enabled,epoch FROM accounts WHERE id=?", (task["account_id"],)
                ).fetchone()
                if (
                    not live
                    or not live["enabled"]
                    or live["epoch"] != task["epoch"]
                    or task["lease_until"] is None
                    or task["lease_until"] <= self.clock()
                ):
                    db.execute(
                        "UPDATE tasks SET state='cancelled',lease=NULL,error='conversation-authority-changed' "
                        "WHERE id=? AND state='running' AND lease=?",
                        (task["id"], task["lease"]),
                    )
                    return False
            if task["kind"] == "conversation" and not current_db(db, task["account_id"], task["id"]):
                db.execute(
                    "UPDATE tasks SET state='cancelled',lease=NULL,error='company-context-changed' "
                    "WHERE id=? AND state='running' AND lease=?",
                    (task["id"], task["lease"]),
                )
                return False
            if (
                task["kind"] == "action"
                and task["args"].get("name") in _EXTERNAL_READ_NOTICES
                and state == "verified"
            ):
                if not self.external_read_receipt_current(
                    db, task["account_id"], task["epoch"], task["args"], result
                ):
                    return False
            if task["kind"]=="action" and task["args"].get("name")=="calendar.cancel" and state=="verified":
                from .calendar_cancel_provider import receipt_matches
                from .contracts import Evidence
                try:
                    valid=receipt_matches(Evidence(**result),task["args"]["arguments"],task["args"]["calendar_cancel_source"])
                except (TypeError,ValueError,KeyError):
                    valid=False
                if not valid or not self.current(task,_db=db):
                    return False
            if (
                task["kind"] == "action"
                and task["args"].get("name") == "tasks.task.create"
                and state == "verified"
            ):
                from .studio_tasks_create import central_receipt_matches

                if not self.current(task, _db=db) or not central_receipt_matches(result):
                    return False
            if (
                task["kind"] == "action"
                and task["args"].get("name") == "microsoft.todo.task.create"
                and state == "verified"
            ):
                from .studio_todo_create import central_receipt_matches

                if not self.current(task, _db=db) or not central_receipt_matches(result):
                    return False
            pending = (
                self._bandwidth_pending(
                    db, task["account_id"], task["id"], task["attempts"], (result or {}).get("external_id")
                )
                if task["kind"] == "sms"
                else None
            )
            conflicting_retry = pending is not None and state == "waiting"
            if conflicting_retry:
                state, error, retry_at = "uncertain", "bandwidth-conflicting-delivery", None
            elif (
                task["kind"] == "sms"
                and state == "waiting"
                and error == "bandwidth-rate-limited"
                and self._bandwidth_handoff_observed(db, task["account_id"], task["id"], task["attempts"])
            ):
                state, error, retry_at = "uncertain", "bandwidth-conflicting-handoff", None
            if task["kind"] == "sms" and state == "waiting" and error == "bandwidth-rate-limited":
                now = self.clock()
                restricted_until = self._bandwidth_retry_at(db, task["account_id"], now)
                if restricted_until > now:
                    retry_at = max(retry_at or 0, restricted_until)
            if (
                task["kind"] == "sms"
                and task["args"].get("messages_binding")
                and state in {"submitted", "uncertain", "waiting"}
            ):
                submission = db.execute(
                    "SELECT result,rcs_submit_phase,json_type(result,'$.rcs_revocation_unconfirmed_at') AS revocation "
                    "FROM tasks WHERE id=? AND state='running' AND lease=?",
                    (task["id"], task["lease"]),
                ).fetchone()
                if submission and submission["rcs_submit_phase"] == "authorized" and state == "waiting":
                    state, retry_at = "uncertain", None
                if submission and submission["rcs_submit_phase"] == "reserved" and state != "waiting":
                    state, result, error, retry_at = "failed", None, "rcs-request-not-started", None
                elif submission and submission["revocation"] == "text":
                    # A signed expiry event cannot replace a definite failure.
                    # Keep uncertainty across acceptance, timeouts or retry suggestions.
                    result = (result or {}) | json.loads(submission["result"])
                    state, error, retry_at = "uncertain", "rcs-revocation-unconfirmed", None
            updated = db.execute(
                "UPDATE tasks SET state=?,result=?,error=?,due=COALESCE(?,due),lease=NULL,"
                "stage=CASE WHEN ?='waiting' THEN 'ready' ELSE stage END "
                "WHERE id=? AND state='running' AND lease=?",
                (state, encode(result), error, retry_at, state, task["id"], task["lease"]),
            ).rowcount
            if not updated:
                return False
            if task["kind"] == "sms" and error == REVIEW_CONTACT_STALE and task.get("sms_review_action"):
                # A submitted part keeps its original receipt and can still receive callbacks.
                db.execute(
                    "UPDATE tasks SET state='cancelled',error=? WHERE account_id=? AND epoch=? "
                    "AND kind='sms' AND sms_review_action=? AND state='waiting' AND stage='ready'",
                    (error, task["account_id"], task["epoch"], task["sms_review_action"]),
                )
            db.execute(
                "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,?,?,?)",
                (task["account_id"], task["id"], state, encode({"error": error}), self.clock()),
            )
            if pending and state in {"submitted", "uncertain"} and not conflicting_retry:
                self.delivery(
                    task["account_id"],
                    task["id"],
                    *pending[:2],
                    bandwidth=True,
                    bandwidth_error_code=pending[2],
                    _db=db,
                )
            if task["kind"] == "sms" and task["args"].get("messages_binding"):
                self._settle_rcs_submission(db, task["account_id"], task["id"])
            if reply:
                presentation = (result or {}).get("presentation", {})
                journal_reply = task["kind"] in {"action", "briefing"} or (
                    task["kind"] == "conversation"
                    and ("work_status" in presentation or "approval_for" in presentation)
                )
                db.execute(
                    "INSERT OR IGNORE INTO messages(account_id,event_id,role,content,created,journal_reply) "
                    "VALUES(?,?,'assistant',?,?,?)",
                    (task["account_id"], task["id"], reply, self.clock(), journal_reply),
                )
                metadata = {}
                if task["kind"] == "conversation" and "signup_source" in presentation:
                    metadata["signup_source"] = presentation["signup_source"]
                    if "site_phone_grant" in presentation:
                        metadata["site_phone_grant"] = presentation["site_phone_grant"]
                if task["kind"] == "conversation" and "approval_for" in presentation:
                    metadata["approval_for"] = presentation["approval_for"]
                if task["kind"] == "conversation" and "calendar_refresh_job" in presentation:
                    metadata["calendar_refresh_job"] = presentation["calendar_refresh_job"]
                if task["kind"] == "conversation" and "work_status" in presentation:
                    metadata["status_reply_digest"] = _reply_digest(reply)
                    target = task["args"].get("status_target")
                    status = presentation["work_status"]
                    if target is not None and (
                        status.get("task_id") == target
                        or task["args"].get("status_followup") == "ambiguous"
                        and status.get("resolution") == "ambiguous"
                    ):
                        metadata["status_target"] = target
                if (
                    (reply_expires is None or self.clock() < reply_expires)
                    and "local_review" not in task["args"]
                    and not task["args"].get("local_review_reconciliation")
                ):
                    verified_google_reply = (
                        task["kind"] == "action"
                        and state == "verified"
                        and (result or {}).get("provider") == "google"
                    )
                    verified_external_reply = (
                        task["kind"] == "action"
                        and state == "verified"
                        and task["args"].get("name") in _EXTERNAL_READ_NOTICES
                        and (result or {}).get("provider") in _READ_PROVIDER_NAMES.values()
                    )
                    if (
                        verified_google_reply and task["args"].get("name") in _GOOGLE_READ_NOTICES
                    ) or verified_external_reply:
                        metadata["read_receipt_digest"] = _reply_digest(encode(result))
                    self._enqueue_reply(
                        db,
                        task,
                        reply,
                        task["id"] + ":reply",
                        metadata=metadata,
                        expires=reply_expires,
                        literal_sms=verified_google_reply or verified_external_reply,
                    )
            return True

    @staticmethod
    def _bandwidth_pending(db, account_id, operation, attempt, receipt=None):
        return db.execute(
            "SELECT json_extract(detail,'$.external_id'),json_extract(detail,'$.delivery'),"
            "json_extract(detail,'$.bandwidth_error_code') FROM activity "
            "WHERE account_id=? AND task_id=? AND event='provider-boundary' "
            "AND json_extract(detail,'$.provider')='bandwidth' "
            "AND json_extract(detail,'$.phase')='terminal-held' AND json_extract(detail,'$.attempt')=? "
            "AND (? IS NULL OR json_extract(detail,'$.external_id')=?) "
            "ORDER BY id DESC LIMIT 1",
            (account_id, operation, attempt, receipt, receipt),
        ).fetchone()

    @staticmethod
    def _bandwidth_handoff_observed(db, account_id, operation, attempt):
        handoff = db.execute(
            "SELECT 1 FROM activity WHERE account_id=? AND task_id=? AND event='provider-boundary' "
            "AND json_extract(detail,'$.provider')='bandwidth' "
            "AND json_extract(detail,'$.phase')='handoff-observed' "
            "AND json_extract(detail,'$.attempt')=? LIMIT 1",
            (account_id, operation, attempt),
        ).fetchone()
        return handoff is not None

    @staticmethod
    def _bandwidth_latest_request_attempt(db, account_id, operation):
        return db.execute(
            "SELECT MAX(COALESCE(json_extract(detail,'$.attempt'),1)) FROM activity "
            "WHERE account_id=? AND task_id=? AND event='provider-boundary' "
            "AND json_extract(detail,'$.provider')='bandwidth' "
            "AND json_extract(detail,'$.phase') IN ('request-authorized','http-response','validated-acceptance')",
            (account_id, operation),
        ).fetchone()[0]

    @staticmethod
    def _bandwidth_retry_at(db, account_id, now):
        deadline = db.execute(
            "SELECT l.retry_not_before FROM bandwidth_sms_limits l JOIN accounts a "
            "ON a.provider_account=l.provider_account "
            "WHERE a.id=? AND a.sms_provider='bandwidth' AND l.retry_not_before>?",
            (account_id, now),
        ).fetchone()
        return now if deadline is None else deadline[0]

    def authorize_bandwidth_request(self, db, task):
        """Mark the last dispatch check before the transport can write."""
        from .contracts import ProviderError

        account_id, operation, attempt = task["account_id"], task["id"], task["attempts"]
        latest = self._bandwidth_latest_request_attempt(db, account_id, operation)
        if latest is not None and latest >= attempt:
            raise ProviderError("bandwidth-request-already-authorized", uncertain=True)
        now = self.clock()
        retry_at = self._bandwidth_retry_at(db, account_id, now)
        if retry_at > now:
            if self.finish(task, "waiting", error="sms-provider-pacing", retry_at=retry_at, _db=db):
                self._release_bandwidth_reservation(db, account_id, operation)
                db.execute("UPDATE tasks SET attempts=MAX(0,attempts-1) WHERE id=?", (operation,))
            return False
        self._record_bandwidth_request(db, task, "request-authorized")
        return True

    def _record_bandwidth_request(self, db, task, phase):
        detail = {"provider": "bandwidth", "phase": phase, "attempt": task["attempts"]}
        db.execute(
            "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,'provider-boundary',?,?)",
            (task["account_id"], task["id"], encode(detail), self.clock()),
        )

    @staticmethod
    def _bandwidth_request_phase(db, account_id, operation, attempt):
        phase = db.execute(
            "SELECT json_extract(detail,'$.phase') FROM activity "
            "WHERE account_id=? AND task_id=? AND event='provider-boundary' "
            "AND json_extract(detail,'$.provider')='bandwidth' AND json_extract(detail,'$.attempt')=? "
            "AND json_extract(detail,'$.phase') IN ('request-reserved','request-authorized') ORDER BY id DESC LIMIT 1",
            (account_id, operation, attempt),
        ).fetchone()
        return phase[0] if phase is not None else None

    def _bandwidth_request_unstarted(self, db, account_id, operation, attempt):
        return self._bandwidth_request_phase(db, account_id, operation, attempt) == "request-reserved"

    @staticmethod
    def _bandwidth_submission_evidence(db, account_id, operation, attempt):
        evidence = db.execute(
            "SELECT DISTINCT json_extract(detail,'$.phase') AS phase,"
            "json_extract(detail,'$.status') AS status,json_extract(detail,'$.external_id') AS external_id "
            "FROM activity "
            "WHERE account_id=? AND task_id=? AND event='provider-boundary' "
            "AND json_extract(detail,'$.provider')='bandwidth' "
            "AND json_extract(detail,'$.phase') IN ('http-response','validated-acceptance') "
            "AND (json_extract(detail,'$.attempt')=? "
            "OR (?=1 AND json_type(detail,'$.attempt') IS NULL))",
            (account_id, operation, attempt, attempt),
        ).fetchall()
        responses = [row["status"] for row in evidence if row["phase"] == "http-response"]
        accepted = [row["external_id"] for row in evidence if row["phase"] == "validated-acceptance"]
        return responses, accepted

    def _bandwidth_rate_limited_attempt(self, db, account_id, row):
        if row["state"] not in {"waiting", "running"} or row["stage"] not in {"ready", "issuing"}:
            return None
        latest = self._bandwidth_latest_request_attempt(db, account_id, row["id"])
        if (
            latest is None
            or latest > row["attempts"]
            or (latest == row["attempts"] and row["state"] == "running")
        ):
            return None
        responses, accepted = self._bandwidth_submission_evidence(db, account_id, row["id"], latest)
        return latest if responses == [429] and not accepted else None

    @staticmethod
    def _release_bandwidth_reservation(db, account_id, operation):
        db.execute(
            "DELETE FROM usage WHERE id=(SELECT id FROM usage WHERE account_id=? AND task_id=? "
            "AND provider='bandwidth-attempt' AND outcome='reserved' ORDER BY id DESC LIMIT 1)",
            (account_id, operation),
        )

    def _stop_bandwidth_retry(self, db, account_id, row, attempt, error):
        # No request was authorized for this claim. Return only its unused reservation.
        if row["state"] == "running" and row["stage"] == "issuing":
            self._release_bandwidth_reservation(db, account_id, row["id"])
        db.execute(
            "UPDATE tasks SET state='uncertain',stage='issuing',error=?,lease=NULL WHERE id=? AND account_id=?",
            (error, row["id"], account_id),
        )
        db.execute(
            "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,'uncertain',?,?)",
            (account_id, row["id"], encode({"error": error, "submission_attempt": attempt}), self.clock()),
        )

    def _record_bandwidth_terminal(self, db, account_id, operation, receipt, outcome, code, attempt, phase):
        detail = {
            "provider": "bandwidth",
            "phase": phase,
            "attempt": attempt,
            "external_id": receipt,
            "delivery": outcome,
        }
        if code is not None:
            detail["bandwidth_error_code"] = code
        db.execute(
            "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,'provider-boundary',?,?)",
            (account_id, operation, encode(detail), self.clock()),
        )

    def _bandwidth_retry_delivery(self, db, account_id, row, receipt, status, code):
        from .bandwidth import valid_message_id
        from .privacy import blocked

        if row["error"] == "bandwidth-conflicting-handoff":
            return "refused"
        conflict = row["error"] == "bandwidth-conflicting-delivery"
        attempt = None if conflict else self._bandwidth_rate_limited_attempt(db, account_id, row)
        if attempt is None and not conflict:
            return None
        if not row["live_bandwidth"] or not valid_message_id(receipt) or blocked(db, account_id, row["id"]):
            return "refused"
        if conflict:
            exact = db.execute(
                "SELECT 1 FROM activity WHERE account_id=? AND task_id=? AND event='provider-boundary' "
                "AND json_extract(detail,'$.provider')='bandwidth' "
                "AND json_extract(detail,'$.phase')='terminal-conflict' "
                "AND json_extract(detail,'$.external_id')=? AND json_extract(detail,'$.delivery')=? "
                "AND json_extract(detail,'$.bandwidth_error_code') IS ? LIMIT 1",
                (account_id, row["id"], receipt, status, code),
            ).fetchone()
            return "duplicate" if exact else "refused"
        self._record_bandwidth_terminal(
            db, account_id, row["id"], receipt, status, code, attempt, "terminal-conflict"
        )
        self._stop_bandwidth_retry(db, account_id, row, attempt, "bandwidth-conflicting-delivery")
        return "held"

    def _recover_bandwidth_submission(self, db, account_id, operation, attempt):
        from .bandwidth import submission_rejection_code, valid_message_id

        request_phase = self._bandwidth_request_phase(db, account_id, operation, attempt)
        if request_phase == "request-reserved":
            retired = db.execute(
                "UPDATE tasks SET state='failed',error='bandwidth-request-not-started' "
                "WHERE account_id=? AND id=? AND kind='sms' AND stage='issuing' AND state='uncertain' "
                "AND attempts=? AND (result IS NULL OR result='null')",
                (account_id, operation, attempt),
            ).rowcount
            if retired:
                self._release_bandwidth_reservation(db, account_id, operation)
            return
        responses, accepted = self._bandwidth_submission_evidence(db, account_id, operation, attempt)
        if len(responses) > 1 or len(accepted) > 1:
            return
        status = responses[0] if len(responses) == 1 else None
        if status == 429 and not accepted and request_phase == "request-authorized":
            self._recover_bandwidth_rate_limit(db, account_id, operation, attempt)
            return
        rejection = submission_rejection_code(status)
        state, result, error = None, None, None
        receipt = None
        if rejection and not accepted:
            state, error = "failed", rejection
        elif status == 202 and len(accepted) == 1 and valid_message_id(accepted[0]):
            state = "submitted"
            receipt = accepted[0]
            result = encode({"external_id": receipt, "delivery": "unknown"})
        if state:
            db.execute(
                "UPDATE tasks SET state=?,result=?,error=? WHERE account_id=? AND id=? "
                "AND kind='sms' AND stage='issuing' AND state='uncertain' AND attempts=? "
                "AND (result IS NULL OR result='null') AND json_type(args,'$.messages_binding') IS NULL",
                (state, result, error, account_id, operation, attempt),
            )
        pending = self._bandwidth_pending(db, account_id, operation, attempt, receipt)
        if pending:
            self.delivery(
                account_id,
                operation,
                *pending[:2],
                bandwidth=True,
                bandwidth_error_code=pending[2],
                recovering=True,
                _db=db,
            )

    def _recover_bandwidth_rate_limit(self, db, account_id, operation, attempt):
        """Resume a lost worker's exact, rejected attempt through the normal outbox."""
        from .presence import current_db

        row = db.execute(
            "SELECT t.id,t.account_id,t.args,t.parent,t.state,t.stage,t.epoch,t.sms_review_action,t.expires,t.due,"
            "a.enabled AND t.epoch=a.epoch AS live FROM tasks t JOIN accounts a ON a.id=t.account_id "
            "WHERE t.id=? AND t.account_id=? AND t.kind='sms' AND a.sms_provider='bandwidth' "
            "AND t.state='uncertain' AND t.stage='issuing' AND t.attempts=? AND t.error='worker-interrupted' "
            "AND (t.result IS NULL OR t.result='null') AND json_type(t.args,'$.messages_binding') IS NULL",
            (operation, account_id, attempt),
        ).fetchone()
        if row is None:
            return
        response = db.execute(
            "SELECT created FROM activity WHERE account_id=? AND task_id=? AND event='provider-boundary' "
            "AND json_extract(detail,'$.provider')='bandwidth' AND json_extract(detail,'$.phase')='http-response' "
            "AND json_extract(detail,'$.attempt')=? AND json_extract(detail,'$.status')=429 LIMIT 2",
            (account_id, operation, attempt),
        ).fetchall()
        if len(response) != 1:
            return
        if self._bandwidth_pending(db, account_id, operation, attempt):
            self._stop_bandwidth_retry(db, account_id, row, attempt, "bandwidth-conflicting-delivery")
            return
        if self._bandwidth_handoff_observed(db, account_id, operation, attempt):
            self._stop_bandwidth_retry(db, account_id, row, attempt, "bandwidth-conflicting-handoff")
            return
        now = self.clock()
        state, error, due = "failed", "bandwidth-rate-limited", row["due"]
        if not row["live"] or not current_db(db, account_id, operation):
            error = "contact-revoked"
        elif row["expires"] <= now:
            error = "expired"
        elif attempt < 3:
            task = {**dict(row), "args": json.loads(row["args"])}
            review_problem = self.review_notice_problem(db, task, row["sms_review_action"])
            if review_problem not in (None, "review-held-for-correction"):
                error = review_problem
            else:
                state = "waiting"
                due = max(response[0]["created"] + 2**attempt, self._bandwidth_retry_at(db, account_id, now))
        db.execute(
            "UPDATE tasks SET state=?,stage=?,error=?,due=? WHERE account_id=? AND id=?",
            (state, "ready" if state == "waiting" else "issuing", error, due, account_id, operation),
        )
        db.execute(
            "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,?,?,?)",
            (account_id, operation, state, encode({"error": error, "submission_attempt": attempt}), now),
        )

    @staticmethod
    def _sms_response_status(db, account_id, operation, attempt):
        response = db.execute(
            "SELECT json_extract(detail,'$.status') FROM activity "
            "WHERE account_id=? AND task_id=? AND event='provider-boundary' "
            "AND json_extract(detail,'$.phase')='http-response' "
            "AND COALESCE(json_extract(detail,'$.attempt'),?)=? ORDER BY id DESC LIMIT 1",
            (account_id, operation, attempt, attempt),
        ).fetchone()
        return response[0] if response else None

    @staticmethod
    def _rcs_held_receipts(db, account_id, operation, attempt):
        return db.execute(
            "SELECT json_extract(detail,'$.delivery') AS delivery FROM activity "
            "WHERE account_id=? AND task_id=? AND event='provider-boundary' "
            "AND json_extract(detail,'$.provider')='google-rbm' "
            "AND json_extract(detail,'$.phase')='terminal-held' AND json_extract(detail,'$.attempt')=? "
            "ORDER BY id",
            (account_id, operation, attempt),
        ).fetchall()

    def _settle_rcs_submission(self, db, account_id, operation):
        """Close one configured attempt before applying its held terminal receipts."""
        from .bandwidth import final_submission_rejection

        task = db.execute(
            "UPDATE tasks SET rcs_submit_phase='finished' WHERE account_id=? AND id=? "
            "AND kind='sms' AND rcs_submit_phase='authorized' AND state IN ('submitted','uncertain','failed') "
            "RETURNING state,attempts,native_message_id,json_extract(args,'$.messages_binding') AS binding",
            (account_id, operation),
        ).fetchone()
        if task is None or task["state"] == "failed":
            return
        status = self._sms_response_status(db, account_id, operation, task["attempts"])
        if status != 409 and final_submission_rejection(status):
            db.execute(
                "UPDATE tasks SET state='failed',result=NULL,error='rcs-rejected' WHERE id=?", (operation,)
            )
            return
        for receipt in self._rcs_held_receipts(db, account_id, operation, task["attempts"]):
            self.delivery(
                account_id,
                None,
                task["native_message_id"],
                receipt["delivery"],
                messages_route=task["binding"].partition(":")[0],
                messages_transport="RCS",
                _db=db,
            )

    def bind_imessage_receipt(self, account_id, operation, route, native_id):
        """Record causal acceptance reported by the trusted iMessage resolver."""
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT state,native_message_id,json_extract(args,'$.messages_binding') FROM tasks "
                "WHERE id=? AND account_id=? AND kind='sms' AND stage='issuing' AND imessage_native_required=1",
                (operation, account_id),
            ).fetchone()
            if row is None or not row[2] or row[2].partition(":")[0] != route:
                return "refused"
            if row[1] is not None:
                return "duplicate" if row[1] == native_id else "refused"
            if (
                row[0] not in ("running", "uncertain", "submitted")
                or db.execute(
                    "SELECT 1 FROM tasks WHERE account_id=? AND native_message_id=?", (account_id, native_id)
                ).fetchone()
            ):
                return "refused"
            now = self.clock()
            recorded_at = utc(now)
            result = {
                "dispatch_id": operation,
                "provider_message_id": native_id,
                "transport": "iMessage",
                "delivery": "unknown",
                "accepted_at": recorded_at,
                "retrieved_at": recorded_at,
            }
            db.execute(
                "UPDATE tasks SET native_message_id=?,state='submitted',result=?,error=NULL,lease=NULL WHERE id=?",
                (native_id, encode(result), operation),
            )
            db.execute(
                "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,'submitted',?,?)",
                (account_id, operation, encode({"provider": "imessage", "native_receipt_bound": True}), now),
            )
            return "reconciled"

    def delivery(
        self,
        account_id,
        operation,
        receipt,
        status,
        *,
        messages_route=None,
        messages_transport="iMessage",
        imessage_message_id=None,
        bandwidth=False,
        bandwidth_error_code=None,
        recovering=False,
        _db=None,
    ):
        if bandwidth and bandwidth_error_code is not None:
            from .bandwidth import delivery_error_code

            bandwidth_error_code = delivery_error_code(bandwidth_error_code, status)
        with self.db() if _db is None else nullcontext(_db) as db:
            if _db is None:
                db.execute("BEGIN IMMEDIATE")
            native = messages_transport == "RCS" and messages_route is not None and operation is None
            match = "native_message_id" if native else "id"
            row = db.execute(
                "SELECT id,result,state,stage,attempts,error,native_message_id,imessage_native_required,"
                "rcs_submit_phase,json_extract(args,'$.messages_binding') AS binding,"
                "EXISTS(SELECT 1 FROM accounts a WHERE a.id=t.account_id AND a.epoch=t.epoch "
                "AND a.sms_provider='bandwidth') AS live_bandwidth FROM tasks t "
                f"WHERE {match}=? AND account_id=? AND kind='sms'",
                (receipt if native else operation, account_id),
            ).fetchone()
            if row is None:
                return "refused"
            if (
                recovering
                and bandwidth
                and row["error"] in {"bandwidth-conflicting-handoff", "bandwidth-conflicting-delivery"}
            ):
                return "refused"
            binding = row["binding"]
            if messages_route != (binding.partition(":")[0] if binding is not None else None):
                return "refused"
            if native and row["rcs_submit_phase"] not in (None, "authorized", "finished"):
                return "refused"
            if row["imessage_native_required"]:
                if (
                    messages_transport != "iMessage"
                    or imessage_message_id is None
                    or row["native_message_id"] != imessage_message_id
                ):
                    return "refused"
            elif imessage_message_id is not None:
                return "refused"
            result = json.loads(row["result"] or "null") or {}
            receipt_key = (
                "provider_message_id"
                if native
                else "dispatch_id"
                if messages_route is not None
                else "external_id"
            )
            if result.get(receipt_key) not in (None, receipt):
                return "refused"
            if bandwidth and not recovering and binding is None and result.get(receipt_key) is None:
                retry_result = self._bandwidth_retry_delivery(
                    db, account_id, row, receipt, status, bandwidth_error_code
                )
                if retry_result is not None:
                    return retry_result
            # An event can contradict a prior 429, but it cannot settle a request
            # that reached only the configured reservation and OAuth stage.
            request_phase = (
                self._bandwidth_request_phase(db, account_id, row["id"], row["attempts"])
                if bandwidth
                else None
            )
            if request_phase == "request-reserved":
                return "refused"
            if row["stage"] != "issuing":
                return "refused"
            previous = row["state"]
            native_uncertain = native and status == "uncertain"
            uncertain_delivery = (bandwidth or native) and status == "uncertain"
            if previous in ("delivered", "undelivered"):
                if uncertain_delivery:
                    return "ignored"
                if previous == status:
                    return "duplicate"
                # RBM can race delivery against revocation. Only delivery
                # confirms the device actually retrieved the message.
                if not (native and previous == "undelivered" and status == "delivered"):
                    return "refused"
            elif previous not in ("running", "submitted", "uncertain"):
                return "refused"
            if native_uncertain and result.get("rcs_revocation_unconfirmed_at"):
                return "duplicate"
            if (
                bandwidth
                and uncertain_delivery
                and previous == "uncertain"
                and result.get(receipt_key) == receipt
                and result.get("delivery") == "unknown"
            ):
                return "duplicate"
            if previous in ("running", "uncertain") and (messages_route is None or native):
                from .bandwidth import final_submission_rejection

                # The response is journaled before the worker saves its final task state.
                if bandwidth:
                    responses, accepted = self._bandwidth_submission_evidence(
                        db, account_id, row["id"], row["attempts"]
                    )
                    if len(responses) > 1 or len(accepted) > 1:
                        return "refused"
                    response = responses[0] if responses else None
                else:
                    response = self._sms_response_status(db, account_id, row["id"], row["attempts"])
                if final_submission_rejection(response) and not (native and response == 409):
                    return "refused"
                if bandwidth:
                    if accepted and accepted[0] != receipt:
                        return "refused"
                    if previous == "running":
                        limit = _BANDWIDTH_PENDING_ID_LIMIT if request_phase == "request-authorized" else 1
                        pending = self._bandwidth_pending(db, account_id, row["id"], row["attempts"], receipt)
                        if pending:
                            if pending[1] == status:
                                return "duplicate"
                            if uncertain_delivery:
                                return "ignored"
                            if pending[1] != "uncertain":
                                return "refused"
                        elif (
                            not accepted
                            and len(pending_bandwidth_receipt_ids(db, account_id, row["id"], row["attempts"]))
                            >= limit
                        ):
                            return "refused"
                        self._record_bandwidth_terminal(
                            db,
                            account_id,
                            row["id"],
                            receipt,
                            status,
                            bandwidth_error_code,
                            row["attempts"],
                            "terminal-held",
                        )
                        return "held"
                    # An HTTP 202 candidate is journaled before the adapter validates
                    # the response's route, operation, exact text and segment count.
                    if response == 429 or (response == 202 and result.get(receipt_key) != receipt):
                        return "refused"
                    if recovering and response is None:
                        return "refused"
                    # Competing IDs for one tag need independent acceptance to identify the message.
                    if (
                        not accepted
                        and result.get(receipt_key) is None
                        and pending_bandwidth_receipt_ids(db, account_id, row["id"], row["attempts"])
                        - {receipt}
                    ):
                        return "refused"
                if native and row["rcs_submit_phase"] == "authorized" and not native_uncertain:
                    held = self._rcs_held_receipts(db, account_id, row["id"], row["attempts"])
                    if held:
                        if held[-1]["delivery"] == status:
                            return "duplicate"
                        if held[-1]["delivery"] == "delivered":
                            return "refused"
                    db.execute(
                        "INSERT INTO activity(account_id,task_id,event,detail,created) "
                        "VALUES(?,?,'provider-boundary',?,?)",
                        (
                            account_id,
                            row["id"],
                            encode(
                                {
                                    "provider": "google-rbm",
                                    "phase": "terminal-held",
                                    "attempt": row["attempts"],
                                    "delivery": status,
                                }
                            ),
                            self.clock(),
                        ),
                    )
                    return "held"
            result.update(
                {
                    receipt_key: receipt,
                    "delivery": "unknown" if uncertain_delivery else status,
                    "retrieved_at": utc(self.clock()),
                }
            )
            if bandwidth and bandwidth_error_code is not None:
                result["bandwidth_error_code"] = bandwidth_error_code
            if messages_route is not None:
                result["transport"] = messages_transport
            if native:
                result["dispatch_id"] = row["id"]
                if status == "undelivered":
                    result["revocation_received_at"] = result["retrieved_at"]
                if native_uncertain:
                    result["rcs_revocation_unconfirmed_at"] = result["retrieved_at"]
                    if previous == "running":
                        # Let the current POST finish while persisting the callback
                        # for the terminal worker result or lease recovery.
                        db.execute("UPDATE tasks SET result=? WHERE id=?", (encode(result), row["id"]))
                        return "held"
            db.execute(
                "UPDATE tasks SET state=?,result=?,lease=NULL WHERE id=?", (status, encode(result), row["id"])
            )
            if bandwidth:
                db.execute(
                    "INSERT INTO activity(account_id,task_id,event,detail,created) "
                    "VALUES(?,?,'provider-boundary',?,?)",
                    (
                        account_id,
                        row["id"],
                        encode(
                            {
                                "provider": "bandwidth",
                                "phase": "terminal-applied",
                                "attempt": row["attempts"],
                                "delivery": status,
                                **(
                                    {"bandwidth_error_code": bandwidth_error_code}
                                    if bandwidth_error_code is not None
                                    else {}
                                ),
                            }
                        ),
                        self.clock(),
                    ),
                )
            return "reconciled"

    def record_bandwidth_handoff(self, account_id, operation, receipt, occurred_at=None):
        """Keep authenticated transport evidence separate from delivery and task state."""
        from .bandwidth import final_submission_rejection, valid_message_id
        from .privacy import blocked

        if not valid_message_id(receipt):
            return "ignored"
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT t.id,t.state,t.stage,t.attempts,json_extract(t.result,'$.external_id') AS message_id "
                "FROM tasks t JOIN accounts a ON a.id=t.account_id AND a.epoch=t.epoch "
                "WHERE t.id=? AND t.account_id=? AND t.kind='sms' "
                "AND (t.stage='issuing' OR (t.state IN ('waiting','running') AND t.stage='ready')) "
                "AND a.sms_provider='bandwidth' AND json_type(t.args,'$.messages_binding') IS NULL",
                (operation, account_id),
            ).fetchone()
            if row is None or blocked(db, account_id, operation):
                return "ignored"
            known = row["message_id"]
            rate_limited = (
                self._bandwidth_rate_limited_attempt(db, account_id, row) if known is None else None
            )
            if rate_limited is None and (row["state"] == "waiting" or row["stage"] == "ready"):
                return "ignored"
            attempt = rate_limited if rate_limited is not None else row["attempts"]
            if self._bandwidth_request_unstarted(db, account_id, operation, attempt):
                return "ignored"
            responses, accepted = self._bandwidth_submission_evidence(db, account_id, operation, attempt)
            if len(responses) > 1 or len(accepted) > 1:
                return "ignored"
            if responses and final_submission_rejection(responses[0]):
                return "ignored"
            if (known is not None and known != receipt) or (accepted and accepted[0] != receipt):
                return "ignored"
            bound = known == receipt or bool(accepted)
            if not bound and row["state"] not in {"running", "waiting"}:
                return "ignored"
            count, duplicate = db.execute(
                "SELECT count(*),max(json_extract(detail,'$.external_id')=?) FROM activity "
                "WHERE account_id=? AND task_id=? AND event='provider-boundary' "
                "AND json_extract(detail,'$.provider')='bandwidth' "
                "AND json_extract(detail,'$.phase')='handoff-observed' AND json_extract(detail,'$.attempt')=?",
                (receipt, account_id, operation, attempt),
            ).fetchone()
            if duplicate:
                return "duplicate"
            if not bound and count >= 4:
                return "ignored"
            now = self.clock()
            record = {
                "provider": "bandwidth",
                "phase": "handoff-observed",
                "attempt": attempt,
                "external_id": receipt,
            }
            if type(occurred_at) in (int, float) and 0 <= occurred_at <= now + 30:
                record["provider_occurred_at"] = utc(occurred_at)
            db.execute(
                "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,'provider-boundary',?,?)",
                (account_id, operation, encode(record), now),
            )
            if rate_limited is not None:
                self._stop_bandwidth_retry(db, account_id, row, rate_limited, "bandwidth-conflicting-handoff")
            return "accepted" if bound else "held"

    def record_sms_boundary(self, account_id, operation, record, *, provider="bandwidth"):
        """Persist transport evidence even when strict acceptance validation fails."""
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            task = db.execute(
                "SELECT t.attempts,t.state,a.provider_account,a.sms_provider FROM tasks t "
                "JOIN accounts a ON a.id=t.account_id "
                "WHERE t.id=? AND t.account_id=? AND t.kind='sms' AND t.stage='issuing'",
                (operation, account_id),
            ).fetchone()
            if task is None:
                raise ValueError("sms-boundary-operation-mismatch")
            observed_at = self.clock()
            if provider == "bandwidth":
                record = {**record, "attempt": task["attempts"]}
                delay = record.pop("retry_delay_seconds", None)
                deadline = record.pop("retry_not_before", None)
                if (
                    task["sms_provider"] == "bandwidth"
                    and record.get("phase") == "http-response"
                    and record.get("status") == 429
                ):
                    if type(delay) is int and 0 <= delay < 10**10:
                        deadline = observed_at + delay
                    if valid_retry_deadline(deadline, observed_at):
                        record["retry_not_before"] = deadline
                        db.execute(
                            "INSERT INTO bandwidth_sms_limits(provider_account,retry_not_before) VALUES(?,?) "
                            "ON CONFLICT(provider_account) DO UPDATE SET "
                            "retry_not_before=MAX(excluded.retry_not_before,bandwidth_sms_limits.retry_not_before)",
                            (task["provider_account"], deadline),
                        )
            db.execute(
                "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,'provider-boundary',?,?)",
                (account_id, operation, encode({"provider": provider, **record}), observed_at),
            )
            if (
                provider == "google-rbm"
                and record.get("phase") == "http-response"
                and task["state"] == "uncertain"
            ):
                self._settle_rcs_submission(db, account_id, operation)
            if (
                provider == "bandwidth"
                and record.get("phase") in ("http-response", "validated-acceptance")
                and task["state"] == "uncertain"
            ):
                self._recover_bandwidth_submission(db, account_id, operation, task["attempts"])

    def record_usage(
        self,
        task,
        provider,
        *,
        units=None,
        unit="request",
        cost=None,
        currency=None,
        latency_ms=None,
        outcome="accepted",
    ):
        with self.db() as db:
            db.execute(
                "INSERT INTO usage(account_id,task_id,provider,units,unit,cost,currency,latency_ms,outcome,created) "
                "VALUES(?,?,?,?,?,?,?,?,?,?)",
                (
                    task["account_id"],
                    task["id"],
                    provider,
                    units,
                    unit,
                    cost,
                    currency,
                    latency_ms,
                    outcome,
                    self.clock(),
                ),
            )

    def reserve_reasoning(self, account_id, event_id, limit):
        """Share one atomic rolling-day request allowance across SMS and voice."""
        if type(limit) is not int or limit <= 0:
            return False
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            account = db.execute("SELECT enabled FROM accounts WHERE id=?", (account_id,)).fetchone()
            used = db.execute(
                "SELECT COUNT(*) FROM usage WHERE account_id=? AND provider='reasoning' AND created>=?",
                (account_id, self.clock() - 86400),
            ).fetchone()[0]
            if not account or not account[0] or used >= limit:
                return False
            db.execute(
                "INSERT INTO usage(account_id,task_id,provider,units,unit,outcome,created) "
                "VALUES(?,?,'reasoning',1,'request','requested',?)",
                (account_id, event_id, self.clock()),
            )
            return True

    def status(self, account_id, limit=25):
        with self.db() as db:
            tasks = [
                dict(r)
                for r in db.execute(
                    "SELECT id,kind,state,error,created,due,result FROM tasks "
                    "WHERE account_id=? ORDER BY created DESC,rowid DESC LIMIT ?",
                    (account_id, limit),
                )
            ]
            usage = [
                dict(r)
                for r in db.execute(
                    "SELECT provider,unit,SUM(units) units,COUNT(*) requests "
                    "FROM usage WHERE account_id=? GROUP BY provider,unit",
                    (account_id,),
                )
            ]
            activity = [
                dict(r)
                for r in db.execute(
                    "SELECT task_id,event,detail,created FROM activity WHERE account_id=? ORDER BY id DESC LIMIT ?",
                    (account_id, limit),
                )
            ]
            usage_recent = [
                dict(r)
                for r in db.execute(
                    "SELECT task_id,provider,units,unit,cost,currency,latency_ms,outcome,created "
                    "FROM usage WHERE account_id=? ORDER BY id DESC LIMIT ?",
                    (account_id, limit),
                )
            ]
            revision_status = [
                dict(r)
                for r in db.execute(
                    "SELECT id,event_id,target_id,state,created,replacement_id,error FROM action_revisions "
                    "WHERE account_id=? ORDER BY created DESC,rowid DESC LIMIT ?",
                    (account_id, limit),
                )
            ]
            privacy_status = [
                dict(row)
                for row in db.execute(
                    "SELECT id,scope,state,updated,result FROM privacy_jobs WHERE account_id=? ORDER BY updated DESC LIMIT ?",
                    (account_id, limit),
                )
            ]
        for task in tasks:
            task["result"] = json.loads(task["result"]) if task["result"] is not None else None
        for event in activity:
            event["detail"] = json.loads(event["detail"])
        return {
            "tasks": tasks,
            "usage": usage,
            "usage_recent": usage_recent,
            "activity": activity,
            "revisions": revision_status,
            "privacy": [{**row, "result": json.loads(row["result"])} for row in privacy_status],
            "worker": self.worker_status(),
        }
