"""Opt-in company contexts and a non-dispatching messages-home journal.

Transport authentication stays with the existing intake. These tables isolate
retrieval, not local-disk access. Source content and simulated connectivity never
authorize work. Reconnection has no executor or retry loop.
"""

import json
import math
import re
import sqlite3
import time

from . import company_guide
from .contracts import ProviderError
from .profiles import effective_profile, is_ending, render_event
from .store import encode, expire_carrier_sessions, identity, utc
from .work_status import HOME_CAPABILITIES, google_write_rate_limited, is_overview


VERSION = "vance-presence-2026-12-07-v7"
CONDITIONS_TOOL = "company.conditions"
_CONDITION_SCOPES = ("link", "environment")
COMPANY_CAPABILITIES = {
    **HOME_CAPABILITIES,
    company_guide.TOOL: company_guide.CAPABILITY,
    CONDITIONS_TOOL: {
        "description": (
            "Answer questions about current conditions in this rehearsal. Choose link when asked if the "
            "simulated link is up, down or confirmed. Choose environment for a current weather, temperature, "
            "sensor or live telemetry question. The host can only verify the saved simulation setting and "
            "the absence of live data. Use company.guide for instructions about how to reconnect."
        ),
        "mutation": False,
        "parameters": {
            "type": "object",
            "properties": {"scope": {"type": "string", "enum": list(_CONDITION_SCOPES)}},
            "required": ["scope"],
            "additionalProperties": False,
        },
    },
}
_HOME_QUEUE = "HOME QUEUE "
_HOME_REVIEW = re.compile(r"home review ([a-f0-9]{32})", re.IGNORECASE)
_GUIDE_COMMAND = re.compile(r"company guide(?: +(.+))?")
_ENVIRONMENT_READ = re.compile(
    r"(?:what(?: is|'s| are)|do (?:we|you) have|can (?:i|we|you) (?:check|get|read|see)) "
    r"(?:(?:the|any|a) )?(?:current|latest|live) "
    r"(?:(?:inside|outside|ambient|cabin) )?"
    r"(?:temperature|weather|telemetry|(?:air )?pressure(?: readings?)?|sensor (?:data|readings?))"
    r"(?: (?:at|in|from|outside|inside) [a-z][a-z0-9 ',_-]{0,80})?"
)
_LINK_CONTROLS = {"company offline", "company online"}
_HUMAN_CONTACT_REQUEST = re.compile(
    r"(?:(?:i (?:want|need|would like) to|i'd (?:rather|like to)|(?:can|could|may) i|"
    r"(?:can|could) you (?:please )?help me|help me|please|let me) )?"
    r"(?:(?:talk|speak|connect) (?:to|with)|contact) "
    r"(?:a (?:real person|person|human)|someone(?: i trust)?|(?P<professional>my (?:therapist|counselor|counsellor)))"
    r"(?: (?:now|instead|please))*"
)
_LOCAL_FALLBACK = (
    "I can't continue the conversation right now. "
    "A short routine, a word game, and home drafts are still available here. "
    "Use Company guide for local procedures. "
    "For a saved draft's status, use HOME STATUS followed by its ID."
)
_MODEL_OUTAGES = {
    "reasoning-deadline-exceeded",
    "reasoning-not-configured",
    "reasoning-not-ready",
    "reasoning-temporarily-unavailable",
    "reasoning-transport-unavailable",
}
KNOWLEDGE = {
    "version": VERSION,
    "source": "bundled nonclinical habitat/dry-crew analog instructions",
    "coverage": "Conversation, optional reflection and messages-home drafts only. No live mission facts.",
    "limits": "Human mission/dive communications take priority. No navigation, life support, vehicle or medical control.",
}
SCHEMA = """
CREATE TABLE IF NOT EXISTS company_state (
 account_id TEXT PRIMARY KEY REFERENCES accounts(id), context TEXT NOT NULL,
 enabled INTEGER NOT NULL, generation INTEGER NOT NULL, muted INTEGER NOT NULL DEFAULT 0,
 link TEXT NOT NULL DEFAULT 'unknown', updated REAL NOT NULL, selected_at REAL, link_changed_at REAL
);
CREATE TABLE IF NOT EXISTS company_turns (
 account_id TEXT NOT NULL REFERENCES accounts(id), event_id TEXT NOT NULL,
 context TEXT NOT NULL, generation INTEGER NOT NULL, command TEXT,
 PRIMARY KEY(account_id,event_id)
);
CREATE TABLE IF NOT EXISTS normal_turns (
 account_id TEXT NOT NULL REFERENCES accounts(id), event_id TEXT NOT NULL,
 generation INTEGER NOT NULL, PRIMARY KEY(account_id,event_id)
);
CREATE TABLE IF NOT EXISTS company_facts (
 account_id TEXT NOT NULL REFERENCES accounts(id), context TEXT NOT NULL, name TEXT NOT NULL,
 content TEXT NOT NULL, source TEXT NOT NULL, updated REAL NOT NULL,
 PRIMARY KEY(account_id,context,name)
);
CREATE TABLE IF NOT EXISTS home_drafts (
 id TEXT PRIMARY KEY, account_id TEXT NOT NULL REFERENCES accounts(id), context TEXT NOT NULL,
 payload TEXT NOT NULL, state TEXT NOT NULL, created REAL NOT NULL, epoch INTEGER NOT NULL,
 review_id TEXT, edit_revision INTEGER NOT NULL DEFAULT 0, last_edit_request TEXT, copy_origin TEXT,
 UNIQUE(account_id,id)
);
CREATE INDEX IF NOT EXISTS home_draft_reviews ON home_drafts(account_id,review_id);
CREATE TABLE IF NOT EXISTS home_draft_retired (
 account_id TEXT NOT NULL REFERENCES accounts(id), context TEXT NOT NULL,
 id TEXT NOT NULL, retired_at REAL NOT NULL, PRIMARY KEY(account_id,context,id)
);
"""
INSTRUCTION = (
    "Company is explicitly enabled in this private retrieval context. You are the same Vance assistant. "
    "Offer nonclinical company, conversation, reflection, a short game or help drafting a message home. "
    "Do not diagnose, claim feelings or infer the person's inner state. Do not reinforce unsupported "
    "beliefs; disagree gently. Never imply exclusive friendship, dependence or pressure to stay/disclose. "
    "Support contacting a real person when wanted, without claiming contact was made. "
    "Check-ins require a separately configured host schedule. This conversation cannot schedule them. "
    "Do not promise follow-ups or external work. When the current owner asks about the saved outcome "
    "of a home draft and company.home_status is listed, select it with empty arguments and leave the "
    "reply empty. The host will supply the saved result or ask for the exact draft. An owner who "
    "supplies the draft ID after that clarification is continuing the status request. Use this for a "
    "status question about existing work. A request to send, resend or approve is a request for new "
    "work, even if phrased as whether you can do it. In that case keep the tool unset. For a saved "
    "draft, explain that HOME REVIEW and exact approval are required where sending is available. "
    "For how-to and where-to questions about the rehearsal controls, select company.guide when listed "
    "and leave the reply empty. Never imply that an ordinary chat message saves a draft. When "
    "company.conditions is listed, use it for current conditions even when you expect no data. Use "
    "scope link for online, offline or confirmed simulation status. Use scope environment for current "
    "temperature, weather or sensor readings. In both cases select the tool and leave the reply empty, "
    "and let the host give the answer. Do not cite tool names in text for the owner. "
    "Company off returns to normal reviewed tasks. "
    "Recall only the supplied context/facts. Explicit Remember commands control durable facts. "
    "Do not infer wellbeing from time spent. Silence and ending are valid choices. "
    "If someone shares a memory and asks for quiet, acknowledge a detail they actually mentioned "
    "in one short sentence, then let the turn end. Respect a request for no questions or advice. "
    "You cannot tell who else is present or whether the room is quiet."
)


def _retire_unsent_home_review(store, db, account_id, draft, *, token_store):
    """Retire the exact review using its deadline or proof from the connector."""
    task_id = draft["review_id"]
    saved = db.execute(
        "SELECT kind,args,state,stage,error,expires,result FROM tasks "
        "WHERE id=? AND account_id=? AND kind='action' AND epoch=?",
        (task_id, account_id, draft["epoch"]),
    ).fetchone()
    if saved is None:
        return False
    try:
        args = json.loads(saved["args"])
        payload = _payload(draft["payload"])
    except (TypeError, ValueError):
        return False
    if not isinstance(args, dict) or args.get("name") != "gmail.send" or args.get("arguments") != payload:
        return False
    if google_write_rate_limited(saved):
        db.execute("UPDATE home_drafts SET state='review-required' WHERE id=?", (draft["id"],))
        return True
    state, stage, error = saved["state"], saved["stage"], saved["error"]
    if stage == "ready":
        expired = state == "failed" and error == "expired"
        if draft["state"] == "review-required" and (
            expired
            or state == "cancelled"
            and error in {"home-link-interrupted", "google-write-not-submitted"}
        ):
            return True
        if expired or (state in {"proposed", "waiting", "running"} and saved["expires"] <= store.clock()):
            state, error, proof = "failed", "expired", "task-expired-before-issuing"
        elif state == "proposed" and not home_review_context_current(db, account_id, task_id):
            state = "cancelled"
            error = proof = "home-review-context-changed"
        else:
            return False
    elif stage == "issuing" and state in {"failed", "uncertain"}:
        if token_store is None:
            return False
        try:
            connection = token_store.status(account_id, timeout=0)
        except sqlite3.OperationalError:
            return False
        if not connection["connected"] or not token_store.write_not_submitted(
            account_id, task_id, args["name"], args["arguments"], connection["subject"]
        ):
            return False
        state, error, proof = "cancelled", "google-write-not-submitted", "google-final-request-refused"
    else:
        return False
    store._cancel(db, account_id, task_id)
    db.execute(
        "UPDATE tasks SET state=?,stage='ready',approved_until=NULL,lease=NULL,lease_until=NULL,"
        "error=? WHERE id=? AND account_id=?",
        (state, error, task_id, account_id),
    )
    db.execute("UPDATE home_drafts SET state='review-required' WHERE id=?", (draft["id"],))
    db.execute(
        "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,'not-dispatched',?,?)",
        (account_id, task_id, encode({"proof": proof}), store.clock()),
    )
    return True


def _fence_home_reviews(store, db, account_id):
    reviews = db.execute(
        "SELECT d.id AS draft_id,t.id AS task_id,t.stage,t.state FROM home_drafts d "
        "JOIN tasks t ON t.id=d.review_id AND t.account_id=d.account_id "
        "WHERE d.account_id=? AND d.state!='review-required' AND t.kind='action' "
        "AND (t.state IN ('proposed','waiting','running','uncertain') "
        "OR (t.state='failed' AND t.error='expired' AND t.stage!='issuing'))",
        (account_id,),
    ).fetchall()
    for review in reviews:
        # Issuing work may already have reached the provider. Reuse the
        # cancellation-request fence and leave its operation attached to the draft.
        store._cancel(db, account_id, review["task_id"])
        if review["stage"] != "issuing" and review["state"] != "uncertain":
            if review["state"] != "failed":
                db.execute(
                    "UPDATE tasks SET approved_until=NULL,error='home-link-interrupted' WHERE id=? AND state='cancelled'",
                    (review["task_id"],),
                )
            db.execute("UPDATE home_drafts SET state='review-required' WHERE id=?", (review["draft_id"],))
            db.execute(
                "INSERT INTO activity(account_id,task_id,event,detail,created) "
                "VALUES(?,?,'home-review-interrupted','{}',?)",
                (account_id, review["task_id"], store.clock()),
            )


def _restore_verified_home_send(db, account_id, draft, token_store, now):
    from .privacy import blocked
    from .provider_time import parse_provider_time
    from .revisions import receipt_matches

    task_id = draft["review_id"]
    if not draft["enabled"] or blocked(db, account_id, task_id):
        return
    try:
        args = json.loads(draft["task_args"])
        payload = _payload(draft["payload"])
    except (TypeError, ValueError):
        return
    if not isinstance(args, dict) or args.get("name") != "gmail.send" or args.get("arguments") != payload:
        return
    receipt = token_store.read_verified_write(account_id, task_id, "gmail.send", payload)
    if receipt is None or receipt.get("verified") is not True or not receipt_matches({"args": args}, receipt):
        return
    retrieved = parse_provider_time(receipt.get("retrieved_at"))
    if retrieved is None or not draft["task_created"] <= retrieved <= now + 1:
        return
    changed = db.execute(
        "UPDATE tasks SET state='verified',result=?,error=NULL WHERE id=? AND account_id=? "
        "AND state='uncertain' AND stage='issuing' AND error='worker-interrupted'",
        (encode(receipt), task_id, account_id),
    ).rowcount
    if not changed:
        return
    db.execute(
        "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,'verified',?,?)",
        (account_id, task_id, encode({"source": "home-worker-recovery"}), now),
    )


def recover_home_link(store, *, local_account: str | None = None, token_store=None):
    """Revalidate saved links for the worker or one newly owned local profile."""
    values: tuple[str, ...]
    if local_account is None:
        accounts = "SELECT id FROM accounts WHERE sms_provider!='local'"
        values = ()
    else:
        accounts = "SELECT id FROM accounts WHERE id=? AND sms_provider='local' AND enabled=1"
        values = (local_account,)
    with store.db() as db:
        db.execute("BEGIN IMMEDIATE")
        now = store.clock()
        # A buffered confirmation from before this worker boot cannot
        # restore a saved offline or unknown link either.
        db.execute(
            "UPDATE company_state SET link_changed_at=MAX(COALESCE(link_changed_at,updated),?) "
            f"WHERE account_id IN ({accounts})",
            (now, *values),
        )
        issuing_home_actions = (
            "t.kind='action' AND t.stage='issuing' "
            f"AND t.account_id IN ({accounts}) "
            "AND EXISTS(SELECT 1 FROM home_drafts d WHERE d.account_id=t.account_id AND d.review_id=t.id)"
        )
        db.execute(
            "UPDATE tasks AS t SET state='uncertain',error='worker-interrupted',"
            "approved_until=NULL,lease=NULL,lease_until=NULL "
            f"WHERE {issuing_home_actions} AND t.state IN ('running','waiting')",
            values,
        )
        if token_store is not None:
            interrupted = db.execute(
                f"SELECT t.account_id,t.id FROM tasks t WHERE {issuing_home_actions} "
                "AND t.state='uncertain' AND t.error='worker-interrupted'",
                values,
            )
            operations: dict[str, list[str]] = {}
            for row in interrupted:
                operations.setdefault(row["account_id"], []).append(row["id"])
            for account_id, ids in operations.items():
                rejected = token_store.rate_limited_operation_ids(account_id, ids)
                db.executemany(
                    "UPDATE tasks SET state='failed',error='google-rate-limited',result=? "
                    "WHERE account_id=? AND id=?",
                    [(encode({"dispatch": "rate-limited"}), account_id, action_id) for action_id in rejected],
                )
                db.executemany(
                    "INSERT INTO activity(account_id,task_id,event,detail,created) "
                    "VALUES(?,?,'home-write-rejection-recovered',?,?)",
                    [(account_id, action_id, encode({"http_status": 429}), now) for action_id in rejected],
                )
                unsent = token_store.unsent_operation_ids(account_id, ids)
                connection_changing = store.google_connection_change(account_id, _db=db) is not None
                drafts = db.execute(
                    "SELECT d.*,t.args AS task_args,t.created AS task_created,a.enabled FROM home_drafts d "
                    "JOIN accounts a ON a.id=d.account_id AND a.epoch=d.epoch "
                    "JOIN tasks t ON t.id=d.review_id AND t.account_id=d.account_id AND t.epoch=d.epoch "
                    "WHERE d.account_id=? AND d.review_id IN (SELECT value FROM json_each(?))",
                    (account_id, encode(sorted(set(ids) - rejected))),
                ).fetchall()
                for draft in drafts:
                    if draft["review_id"] in unsent:
                        _retire_unsent_home_review(store, db, account_id, draft, token_store=token_store)
                    elif not connection_changing:
                        _restore_verified_home_send(db, account_id, draft, token_store, now)
        links = db.execute(
            "SELECT s.account_id,s.generation,s.enabled FROM company_state s "
            f"WHERE s.link='online' AND s.account_id IN ({accounts})",
            values,
        ).fetchall()
        for link in links:
            account_id = link["account_id"]
            _fence_home_reviews(store, db, account_id)
            if link["enabled"]:
                # Preserve accepted local draft intake in this same context.
                # Other pending turns still lose their old link generation.
                db.execute(
                    "WITH pending(id,source) AS (SELECT t.id,json_extract(t.args,'$.event_id') FROM tasks t "
                    "JOIN company_turns c ON c.account_id=t.account_id AND c.event_id=t.id "
                    "WHERE t.account_id=? AND c.generation=? AND t.kind='conversation' "
                    "AND t.state IN ('waiting','running') AND instr(upper(ltrim(json_extract(t.args,'$.text'))),?)=1) "
                    "UPDATE company_turns SET generation=generation+1 WHERE account_id=? AND generation=? "
                    "AND event_id IN (SELECT id FROM pending UNION SELECT source FROM pending)",
                    (account_id, link["generation"], _HOME_QUEUE, account_id, link["generation"]),
                )
            db.execute(
                "UPDATE company_state SET link='unknown',generation=generation+enabled,updated=? "
                "WHERE account_id=?",
                (now, account_id),
            )
            db.execute(
                "INSERT INTO activity(account_id,event,detail,created) "
                "VALUES(?,'home-link-unconfirmed-after-worker-start','{}',?)",
                (account_id, now),
            )


def private_action(db, account_id, task_id):
    """Find Company provenance, including replacements saved by earlier workers."""
    return (
        db.execute(
            "WITH RECURSIVE lineage(id) AS (SELECT id FROM tasks WHERE id=? AND account_id=? AND kind='action' "
            "UNION SELECT r.target_id FROM action_revisions r "
            "JOIN lineage l ON r.replacement_id=l.id WHERE r.account_id=? AND r.target_id IS NOT NULL) "
            "SELECT 1 FROM lineage l WHERE EXISTS(SELECT 1 FROM company_turns c "
            "WHERE c.account_id=? AND c.event_id=l.id) OR EXISTS(SELECT 1 FROM owner_action_links o "
            "JOIN company_turns c ON c.account_id=o.account_id AND c.event_id=o.event_id "
            "WHERE o.account_id=? AND o.action_id=l.id) OR EXISTS(SELECT 1 FROM home_drafts d "
            "WHERE d.account_id=? AND d.review_id=l.id) LIMIT 1",
            (task_id, account_id, account_id, account_id, account_id, account_id),
        ).fetchone()
        is not None
    )


def private_revision_turn(db, account_id, event_id):
    """Identify old normal-channel replies to a correction of Company work."""
    row = db.execute(
        "SELECT target_id FROM action_revisions WHERE account_id=? AND id IN ("
        "SELECT revision_id FROM revision_turns WHERE account_id=? AND event_id=? "
        "UNION SELECT json_extract(args,'$.revision_id') FROM tasks WHERE account_id=? AND id=? "
        "AND kind IN ('conversation','revision_reconcile'))",
        (account_id, account_id, event_id, account_id, event_id),
    ).fetchone()
    return row is not None and private_action(db, account_id, row["target_id"])


def unbound_private_action(db, account_id, task_id):
    return (
        private_action(db, account_id, task_id)
        and not db.execute(
            "SELECT 1 FROM home_drafts WHERE account_id=? AND review_id=?", (account_id, task_id)
        ).fetchone()
    )


def home_review_online(db, account_id, task_id):
    row = db.execute(
        "SELECT s.link FROM home_drafts d LEFT JOIN company_state s ON s.account_id=d.account_id "
        "WHERE d.account_id=? AND d.review_id=?",
        (account_id, task_id),
    ).fetchone()
    if row is not None:
        return row["link"] == "online"
    # A Company action without its active draft binding has no home review authority.
    return not private_action(db, account_id, task_id)


def home_review_context_current(db, account_id, task_id, *, source_event_id=None):
    """Bind a proposed home review and an incoming approval to the same private session."""
    row = db.execute(
        "SELECT s.enabled=1 AND s.context=d.context AND r.context=d.context AND r.generation=s.generation "
        "AND (? IS NULL OR (a.context=d.context AND a.generation=s.generation)) AS current "
        "FROM home_drafts d LEFT JOIN company_state s ON s.account_id=d.account_id "
        "LEFT JOIN company_turns r ON r.account_id=d.account_id AND r.event_id=d.review_id "
        "LEFT JOIN company_turns a ON a.account_id=d.account_id AND a.event_id=? "
        "WHERE d.account_id=? AND d.review_id=?",
        (source_event_id, source_event_id, account_id, task_id),
    ).fetchone()
    return row is None or bool(row["current"])


_COMPANY_ON = re.compile(r"company on(?: ([a-z0-9_-]{1,32}))?[.! ]*", re.IGNORECASE)


def _crosses_company_selection(text, sent_at, timezone, selected_at):
    from .company_controls import is_stop_text, parse
    from .policy import parse_contact_request

    if selected_at is None or sent_at >= selected_at:
        return False
    # Explicit stops still protect the account across a context switch.
    if is_stop_text(text) or _COMPANY_ON.fullmatch(text.strip()):
        return False
    command = parse(text, timezone)
    if command and command["kind"] == "schedule":
        return False
    contact = parse_contact_request(text, sent_at, timezone)
    return not (contact and contact.get("temporary_restriction") is not None)


def rejects_earlier_context_text(db, account, text, sent_at):
    """Reject timed text whose original context can no longer be assigned."""
    from .company_controls import context_selected_at

    state = db.execute(
        "SELECT account_id,selected_at FROM company_state WHERE account_id=?", (account["id"],)
    ).fetchone()
    return _crosses_company_selection(text, sent_at, account["timezone"], context_selected_at(db, state))


def repair_company_context_queue(db, now):
    """Retire legacy timed turns proved stale at their original intake boundary."""
    from .company_controls import bind_recall, journal_selection_time

    candidates = db.execute(
        "SELECT t.id AS task_id,t.account_id,r.event_id,m.id AS message_id,m.content,"
        "COALESCE(m.intake_timezone,a.timezone) AS timezone,"
        "MIN(r.created,COALESCE(r.bandwidth_created_at,r.rcs_sent_at,r.imessage_sent_at,r.telegram_sent_at)) AS sent_at "
        "FROM tasks t JOIN accounts a ON a.id=t.account_id "
        "JOIN receipts r ON r.account_id=t.account_id AND r.event_id=json_extract(t.args,'$.event_id') "
        "JOIN messages m ON m.account_id=r.account_id AND m.event_id=r.event_id AND m.role='user' "
        "WHERE t.kind='conversation' AND t.state IN ('waiting','running') AND t.stage!='issuing' "
        "AND COALESCE(r.bandwidth_created_at,r.rcs_sent_at,r.imessage_sent_at,r.telegram_sent_at) IS NOT NULL"
    ).fetchall()
    for row in candidates:
        account_id = row["account_id"]
        selected_at = journal_selection_time(db, account_id, before_message_id=row["message_id"])
        if not _crosses_company_selection(row["content"], row["sent_at"], row["timezone"], selected_at):
            continue
        db.execute(
            "UPDATE tasks SET state='cancelled',lease=NULL,lease_until=NULL,error='company-context-stale-input' "
            "WHERE id=?",
            (row["task_id"],),
        )
        bind_recall(db, account_id, row["event_id"], None, exclude=True)
        bind_recall(db, account_id, row["task_id"], None, exclude=True)
        db.execute(
            "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,?,?,?)",
            (
                account_id,
                row["task_id"],
                "company-context-legacy-retired",
                encode({"source": row["event_id"]}),
                now,
            ),
        )


def bind_turn(store, db, account_id, event_id, text, *, channel="sms", messages_binding=None):
    """Bind the authenticated turn once, inside its existing intake transaction."""
    saved = db.execute(
        "SELECT * FROM company_turns WHERE account_id=? AND event_id=?", (account_id, event_id)
    ).fetchone()
    if saved:
        return dict(saved)
    if db.execute(
        "SELECT 1 FROM normal_turns WHERE account_id=? AND event_id=?", (account_id, event_id)
    ).fetchone():
        return None  # A replay cannot move a previously normal turn into company.
    state = db.execute("SELECT * FROM company_state WHERE account_id=?", (account_id,)).fetchone()
    from .company_controls import bind as bind_control
    from .company_controls import context_selected_at, signed_text_time

    control = bind_control(
        store, db, account_id, event_id, text, state, channel=channel, messages_binding=messages_binding
    )
    if control:
        from .company_controls import bind_recall

        bind_recall(
            db,
            account_id,
            event_id,
            control["context"],
            exclude=control["command"] == "settings-context-changed",
        )
        return control
    start = _COMPANY_ON.fullmatch(text.strip())
    normalized = text.strip().lower().rstrip(".! ")
    stop = normalized == "company off"
    muted = bool(state and state["muted"])
    signed_at = signed_text_time(db, account_id, event_id) if start and channel == "sms" else None
    prior_selection = context_selected_at(db, state) if start or stop else None
    if signed_at is not None and prior_selection is not None and signed_at < prior_selection:
        context, generation, command = state["context"], state["generation"], "context-selection-superseded"
    elif start or stop:
        context = start[1].lower() if start and start[1] else (state["context"] if state else "personal")
        pending = (
            db.execute(
                "SELECT 1 FROM privacy_jobs WHERE id=? AND state!='complete'",
                (identity(account_id, "company-content-erasure", context),),
            ).fetchone()
            if start
            else None
        )
        if pending:
            generation = state["generation"] if state else 0
            db.execute(
                "INSERT INTO company_turns VALUES(?,?,?,?,?)",
                (account_id, event_id, context, generation, "erasure-pending"),
            )
            return dict(
                account_id=account_id,
                event_id=event_id,
                context=context,
                generation=generation,
                command="erasure-pending",
            )
        generation = state["generation"] + 1 if state else 1
        now = store.clock()
        selected_at = now if signed_at is None else signed_at
        if prior_selection is not None:
            selected_at = max(selected_at, prior_selection)
        db.execute(
            "INSERT INTO company_state(account_id,context,enabled,generation,updated,selected_at) VALUES(?,?,?,?,?,?) "
            "ON CONFLICT(account_id) DO UPDATE SET context=excluded.context,enabled=excluded.enabled,"
            "generation=excluded.generation,muted=?,updated=excluded.updated,selected_at=excluded.selected_at",
            (account_id, context, int(bool(start)), generation, now, selected_at, int(muted)),
        )
        command = "on" if start else "off"
        if stop:
            from .company_controls import stop as stop_checkins

            stop_checkins(db, account_id, context, source=event_id, now=now)
    elif normalized in {"priority mute", "human channel"} or (
        normalized == "resume company" and state and (state["enabled"] or muted)
    ):
        context = state["context"] if state else "personal"
        command = "resume" if normalized == "resume company" else "mute"
        resume_at = (
            signed_text_time(db, account_id, event_id) if command == "resume" and channel == "sms" else None
        )
        if muted and resume_at is not None and resume_at <= state["updated"]:
            generation, command = state["generation"], "resume-superseded"
        else:
            generation = state["generation"] + 1 if state else 1
            db.execute(
                "INSERT INTO company_state(account_id,context,enabled,generation,muted,updated) VALUES(?,?,0,?,?,?) "
                "ON CONFLICT(account_id) DO UPDATE SET generation=excluded.generation,muted=excluded.muted,updated=excluded.updated",
                (account_id, context, generation, int(command == "mute"), store.clock()),
            )
    elif state and (state["enabled"] or normalized in _LINK_CONTROLS):
        context, generation, command = state["context"], state["generation"], None
        link_boundary = state["link_changed_at"]
        if link_boundary is None and state["link"] != "unknown":
            link_boundary = state["updated"]  # Journals written before link ordering was stored separately.
        if normalized in _LINK_CONTROLS:
            link = normalized.split()[1]
            checked_at = (
                signed_text_time(db, account_id, event_id) if link == "online" and channel == "sms" else None
            )
            changed = link != state["link"]
            if (
                changed
                and checked_at is not None
                and link_boundary is not None
                and checked_at <= link_boundary
            ):
                command = "link-confirmation-superseded"
            elif link == "offline" or changed:
                _fence_home_reviews(store, db, account_id)
                generation += int(changed and state["enabled"])
                now = store.clock()
                db.execute(
                    "UPDATE company_state SET generation=?,link=?,updated=?,link_changed_at=? WHERE account_id=?",
                    (
                        generation,
                        link,
                        now if changed else state["updated"],
                        now if link_boundary is None else max(now, link_boundary),
                        account_id,
                    ),
                )
        elif channel == "sms" and state["link"] == "online" and _HOME_REVIEW.fullmatch(text.strip()):
            requested_at = signed_text_time(db, account_id, event_id)
            if requested_at is not None and link_boundary is not None and requested_at <= link_boundary:
                command = "home-review-superseded"
    else:
        inserted = (
            db.execute(
                "INSERT OR IGNORE INTO normal_turns VALUES(?,?,?)",
                (account_id, event_id, state["generation"] if state else 0),
            ).rowcount
            == 1
        )
        from .studio_conversation_focus import bind_new_turn

        focus = db.execute(
            "SELECT updated FROM normal_conversation_focus WHERE account_id=?", (account_id,)
        ).fetchone()
        if focus is None or _after_focus_boundary(db, account_id, event_id, channel, focus[0]):
            bind_new_turn(db, account_id, event_id, inserted=inserted)
        return None
    if command == "mute" or (command == "on" and context == "drycrew"):
        expire_carrier_sessions(db, account_id)
    db.execute(
        "INSERT INTO company_turns VALUES(?,?,?,?,?)", (account_id, event_id, context, generation, command)
    )
    wording = text.strip()
    if channel == "sms" and command is None and wording.upper().startswith(_HOME_QUEUE):
        # The authenticated receipt and local draft commit together. A link
        # change or expired reply must not discard an already accepted draft.
        try:
            payload = _payload(wording[len(_HOME_QUEUE) :])
        except ValueError:
            pass  # The reply worker supplies the existing format explanation.
        else:
            _save_home_draft(db, account_id, context, event_id, payload, store.clock())
    if channel == "sms" and text.strip().lower().rstrip(".! ") == "company erase":
        from .privacy import request_in_db

        request_in_db(store, db, account_id, context, event_id)
    from .company_controls import bind_recall

    bind_recall(
        db,
        account_id,
        event_id,
        context,
        exclude=command
        in {"context-selection-superseded", "link-confirmation-superseded", "home-review-superseded"},
    )
    return dict(
        account_id=account_id, event_id=event_id, context=context, generation=generation, command=command
    )


def _after_focus_boundary(db, account_id, event_id, channel, boundary):
    # Local VoiceSession creates the exact turn in this intake transaction;
    # unlike carrier voice, its provenance is not an earlier signed note.
    if channel == "voice" and event_id.startswith("local-voice:"):
        return bool(
            db.execute(
                "SELECT 1 FROM sqlite_master WHERE name='local_voice_turns' AND type='table'"
            ).fetchone()
            and db.execute(
                "SELECT 1 FROM local_voice_turns WHERE account_id=? AND event_id=? AND state='generating'",
                (account_id, event_id),
            ).fetchone()
        )
    if channel == "voice":
        if not (
            event_id.startswith("voice:")
            and db.execute(
                "SELECT 1 FROM sqlite_master WHERE name='voice_events' AND type='table'"
            ).fetchone()
        ):
            return False
        sent = db.execute(
            "SELECT MIN(m.created,v.created,COALESCE(v.provider_time,v.created)) FROM voice_events v "
            "JOIN messages m ON m.account_id=v.account_id AND m.event_id=v.event_id AND m.role='user' "
            "WHERE v.account_id=? AND v.event_id=? AND m.created=v.created",
            (account_id, event_id),
        ).fetchone()
    else:
        # Text receipt arrival alone cannot establish its actual send time.
        sent = db.execute(
            "SELECT MIN(created,COALESCE(bandwidth_created_at,rcs_sent_at,imessage_sent_at,telegram_sent_at)) "
            "FROM receipts WHERE account_id=? AND event_id=? AND "
            "COALESCE(bandwidth_created_at,rcs_sent_at,imessage_sent_at,telegram_sent_at) IS NOT NULL",
            (account_id, event_id),
        ).fetchone()
    return bool(
        sent is not None
        and type(sent[0]) in (int, float)
        and math.isfinite(sent[0])
        and type(boundary) in (int, float)
        and math.isfinite(boundary)
        and sent[0] > boundary
    )


def alias(db, account_id, source, target):
    inserted = (
        db.execute(
            "INSERT OR IGNORE INTO normal_turns SELECT account_id,?,generation FROM normal_turns "
            "WHERE account_id=? AND event_id=?",
            (target, account_id, source),
        ).rowcount
        == 1
    )
    from .studio_conversation_focus import bind_alias, event_serial

    # Existing unbound events must never gain provenance from a later alias.
    if inserted:
        bind_alias(db, account_id, source, target)
    else:
        original, existing = event_serial(db, account_id, source), event_serial(db, account_id, target)
        if original is not None and existing is not None and original != existing:
            raise ValueError("conversation-focus-alias-conflict")
    db.execute(
        "INSERT OR IGNORE INTO company_turns SELECT account_id,?,context,generation,command "
        "FROM company_turns WHERE account_id=? AND event_id=?",
        (target, account_id, source),
    )
    db.execute(
        "INSERT OR IGNORE INTO company_recall_exclusions SELECT account_id,? "
        "FROM company_recall_exclusions WHERE account_id=? AND event_id=?",
        (target, account_id, source),
    )


def turn(store, account_id, event_id):
    with store.db() as db:
        row = db.execute(
            "SELECT * FROM company_turns WHERE account_id=? AND event_id=?", (account_id, event_id)
        ).fetchone()
    return dict(row) if row else None


def current_db(db, account_id, event_id):
    from .privacy import blocked

    if blocked(db, account_id, event_id):
        return False
    row = db.execute(
        "SELECT c.generation,s.generation AS live FROM company_turns c "
        "LEFT JOIN company_state s ON s.account_id=c.account_id WHERE c.account_id=? AND c.event_id=?",
        (account_id, event_id),
    ).fetchone()
    if row:
        return row["generation"] == row["live"]
    normal = db.execute(
        "SELECT generation FROM normal_turns WHERE account_id=? AND event_id=?", (account_id, event_id)
    ).fetchone()
    state = db.execute("SELECT generation FROM company_state WHERE account_id=?", (account_id,)).fetchone()
    if normal:
        return normal["generation"] == (state["generation"] if state else 0)
    if state and state["generation"]:
        # Legacy, unbound conversational output cannot establish which side of
        # an already-recorded transition it belongs to. Do not replay it. Action
        # receipts/reviews with action parents retain their separate authority.
        legacy = db.execute(
            "SELECT 1 FROM tasks t LEFT JOIN tasks p ON p.id=t.parent AND p.account_id=t.account_id "
            "WHERE t.account_id=? AND t.id=? AND (t.kind='conversation' OR t.kind='sms' AND p.kind='conversation') "
            "UNION ALL SELECT 1 FROM messages WHERE account_id=? AND event_id=? AND role='user' LIMIT 1",
            (account_id, event_id, account_id, event_id),
        ).fetchone()
        if legacy:
            return False
    return True


def current(store, account_id, event_id):
    with store.db() as db:
        return current_db(db, account_id, event_id)


def _assert_current(store, db, account, event_id, live):
    row = db.execute("SELECT enabled,epoch FROM accounts WHERE id=?", (account["id"],)).fetchone()
    if not row or not row["enabled"] or row["epoch"] != account["epoch"] or not live():
        raise ProviderError("company-turn-expired")
    if not current_db(db, account["id"], event_id):
        raise ProviderError("company-context-changed")


def _state(store, account_id):
    with store.db() as db:
        return dict(db.execute("SELECT * FROM company_state WHERE account_id=?", (account_id,)).fetchone())


def inspect(store, account_id, context):
    """Owner-local view; callers must keep its private content out of routine logs."""
    store.account(account_id)
    with store.db() as db:
        facts = [
            dict(r)
            for r in db.execute(
                "SELECT name,content,source,updated FROM company_facts WHERE account_id=? AND context=?",
                (account_id, context),
            )
        ]
        drafts = [
            dict(r)
            for r in db.execute(
                "SELECT d.id,d.payload,d.state,d.created,d.review_id,t.state AS action_state,t.result AS receipt "
                "FROM home_drafts d LEFT JOIN tasks t ON t.id=d.review_id WHERE d.account_id=? AND d.context=?",
                (account_id, context),
            )
        ]
    for draft in drafts:
        draft["payload"] = json.loads(draft["payload"])
        draft["receipt"] = json.loads(draft["receipt"]) if draft["receipt"] else None
    from .company_controls import settings

    controls = settings(store, account_id, context)
    return {
        "context": context,
        "facts": facts,
        "drafts": drafts,
        "knowledge": {**KNOWLEDGE, "guide": company_guide.index()},
        "controls": controls,
        "check_ins": controls["cadence"],
        "privacy": "retrieval isolation; local audit copies may remain",
    }


def _payload(raw):
    def unique(pairs):
        value = {}
        for key, item in pairs:
            if key in value:
                raise ValueError("home-duplicate-field")
            value[key] = item
        return value

    try:
        value = json.loads(raw, object_pairs_hook=unique)
    except (ValueError, RecursionError):
        raise ValueError("home-payload-json-required") from None
    return _validate_payload(value)


def _validate_payload(value):
    if type(value) is not dict or set(value) != {"to", "subject", "body"}:
        raise ValueError("home-to-subject-body-required")
    if not all(type(v) is str and v.strip() and "\x00" not in v for v in value.values()):
        raise ValueError("home-text-required")
    if not re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}", value["to"]):
        raise ValueError("home-exact-email-required")
    if "\r" in value["subject"] or "\n" in value["subject"] or len(encode(value)) > 900:
        raise ValueError("home-payload-too-long-or-invalid-subject")
    encode(value).encode("utf-8")  # Refuse unpaired escape sequences before SQLite.
    return value


def _home_draft_retired(db, account_id, context, draft_id):
    return db.execute("SELECT 1 FROM home_draft_retired WHERE account_id=? AND context=? AND id=?",(account_id,context,draft_id)).fetchone() is not None


def _save_home_draft(db, account_id, context, event_id, payload, now):
    draft_id = identity(account_id, "home-draft", event_id)
    if _home_draft_retired(db,account_id,context,draft_id):
        return None
    db.execute(
        "INSERT OR IGNORE INTO home_drafts(id,account_id,context,payload,state,created,epoch) "
        "SELECT ?,id,?,?,'queued-local',?,epoch FROM accounts WHERE id=? AND enabled=1",
        (draft_id, context, encode(payload), now, account_id),
    )
    return draft_id


def browser_home_drafts(store, account_id, command, live):
    """Edit local drafts under the active browser session and Company generation."""
    from .company_controls import local_crew_mute_pending

    operation = command.get("operation")
    scope, request = command.get("scope"), command.get("request")
    common = {"type", "operation", "scope", "request"}
    fields = {
        "list": {"offset"},
        "read": {"id"},
        "save": {"payload"},
        "update": {"id", "version", "payload"},
        "copy": {"id", "version", "payload"},
    }
    if (
        type(operation) is not str
        or operation not in fields
        or set(command) != common | fields[operation]
        or type(scope) is not int
        or type(request) is not str
        or not re.fullmatch(r"[0-9a-f]{24}", request)
    ):
        raise ValueError("home-invalid-command")
    draft_id = command.get("id")
    if operation in {"read", "update", "copy"} and (
        type(draft_id) is not str or not re.fullmatch(r"[0-9a-f]{32}", draft_id)
    ):
        raise ValueError("home-invalid-command")
    offset = command.get("offset")
    if operation == "list" and (type(offset) is not int or not 0 <= offset <= 2**31 - 1):
        raise ValueError("home-invalid-command")
    creating = operation in {"save", "copy"}
    editing = creating or operation == "update"
    payload = encode(_validate_payload(command["payload"])) if editing else None
    with store.db(timeout=0.5) as db:
        db.execute("BEGIN IMMEDIATE" if editing else "BEGIN")
        state = db.execute(
            "SELECT s.context,s.generation,s.enabled,s.muted,a.epoch,a.sms_provider FROM company_state s "
            "JOIN accounts a ON a.id=s.account_id WHERE s.account_id=?",
            (account_id,),
        ).fetchone()
        if (
            not live(db)
            or not state
            or not state["enabled"]
            or state["muted"]
            or state["generation"] != scope
        ):
            raise ValueError("home-context-changed")
        if state["sms_provider"] == "local" and local_crew_mute_pending(store, db, account_id):
            raise ValueError("home-priority-mute-pending")
        context, epoch = state["context"], state["epoch"]
        if db.execute(
            "SELECT 1 FROM privacy_jobs WHERE id=? AND state!='complete'",
            (identity(account_id, "company-content-erasure", context),),
        ).fetchone():
            raise ValueError("home-context-changed")
        if operation == "list":
            rows = db.execute(
                "SELECT id,state,json_extract(payload,'$.subject') AS subject FROM home_drafts "
                "WHERE account_id=? AND context=? ORDER BY created DESC,id DESC LIMIT 21 OFFSET ?",
                (account_id, context, offset),
            ).fetchall()
            return {"drafts": [dict(row) for row in rows[:20]], "more": len(rows) > 20}
        if draft_id is not None and _home_draft_retired(db,account_id,context,draft_id):
            raise ValueError("home-draft-unavailable")
        if creating:
            origin = None
            if operation == "copy":
                source = db.execute(
                    "SELECT copy_origin,edit_revision FROM home_drafts WHERE id=? AND account_id=? AND context=?",
                    (draft_id, account_id, context),
                ).fetchone()
                if not source:
                    raise ValueError("home-draft-unavailable")
                if command["version"] != identity("home-draft-edit", draft_id, source["edit_revision"]):
                    raise ValueError("home-draft-changed")
                origin = source["copy_origin"] or draft_id
                draft_id = identity(account_id, context, "browser-home-draft-copy", draft_id, request)
            else:
                draft_id = identity(account_id, context, "browser-home-draft", request)
            if _home_draft_retired(db,account_id,context,draft_id):
                raise ValueError("home-draft-unavailable")
            db.execute(
                "INSERT OR IGNORE INTO home_drafts(id,account_id,context,payload,state,created,epoch,copy_origin) "
                "VALUES(?,?,?,?,'queued-local',?,?,?)",
                (draft_id, account_id, context, payload, store.clock(), epoch, origin),
            )
        draft = db.execute(
            "SELECT payload,state,epoch,review_id,edit_revision,last_edit_request FROM home_drafts "
            "WHERE id=? AND account_id=? AND context=?",
            (draft_id, account_id, context),
        ).fetchone()
        if not draft:
            raise ValueError("home-draft-unavailable")
        editable = draft["state"] == "queued-local" and draft["review_id"] is None and draft["epoch"] == epoch
        saved = draft["payload"]
        revision = draft["edit_revision"]
        version = identity("home-draft-edit", draft_id, revision)
        if creating and saved != payload:
            raise ValueError("home-draft-changed")
        if operation == "update":
            if not editable:
                raise ValueError("home-draft-changed")
            if request == draft["last_edit_request"]:
                # The first save can commit before the browser receives its reply.
                if saved != payload or command["version"] != identity(
                    "home-draft-edit", draft_id, revision - 1
                ):
                    raise ValueError("home-draft-changed")
            else:
                if command["version"] != version:
                    raise ValueError("home-draft-changed")
                revision += 1
                db.execute(
                    "UPDATE home_drafts SET payload=?,edit_revision=?,last_edit_request=? WHERE id=?",
                    (payload, revision, request, draft_id),
                )
                saved = payload
                version = identity("home-draft-edit", draft_id, revision)
        return {
            "draft": {
                "id": draft_id,
                "payload": json.loads(saved),
                "state": draft["state"],
                "version": version,
                "editable": editable,
            }
        }


def human_contact_reply(text, context):
    """Explicit human-contact requests bypass inference; no contact is dispatched."""
    normalized = text.strip().casefold().replace("’", "'").rstrip(".!? ")
    match = _HUMAN_CONTACT_REQUEST.fullmatch(normalized)
    if match:
        if professional := match["professional"]:
            role = professional.removeprefix("my ")
            return f"Use your usual number or patient portal to reach your {role}. I'll leave you space to do that."
        if context in {"habitat", "drycrew"}:
            return "You can call or text someone you trust, or use your crew's separate human channel."
        return "You can call or text someone you trust. We can pause here."
    return None


def respond(
    pilot, account, text, event_id, live, *, channel, cancellation=None, timings=None, messages_binding=None
):
    """Return (reply, proposed action ID), or None outside opt-in company."""
    store, account_id = pilot.store, account["id"]
    local_profile = account.get("sms_provider") == "local"
    if channel == "voice" and text.strip().lower().rstrip(".! ") == "company erase":
        if local_profile:
            return (
                "Use Company clear to remove this profile's saved facts, history and unreviewed drafts.",
                None,
            )
        return (
            "For local content erasure, send Company erase by authenticated SMS or use local account controls. Nothing was erased by voice.",
            None,
        )
    from .work_status import HOME_STATUS, HOME_STATUS_TOOL, HOME_UNAVAILABLE, refresh

    home_status = HOME_STATUS.fullmatch(text.strip())
    home_recheck = text.strip().upper() == "HOME RECHECK"
    guide = _GUIDE_COMMAND.fullmatch(text.strip().casefold().rstrip(".!? "))
    binding = turn(store, account_id, event_id)
    if not binding:
        if text.strip().lower().rstrip(".! ") == "company erase":
            return (
                "Choose the company context first with Company on <name>, then Company erase. Nothing was erased.",
                None,
            )
        if home_status or home_recheck:
            return HOME_UNAVAILABLE, None
        if guide:
            return "Choose a Company context with Company on <name> to open the offline guide.", None
        return None

    def read_home(target_id=None):
        started = time.perf_counter()
        with store.db() as db:
            db.execute("BEGIN")
            _assert_current(store, db, account, event_id, live)
            reply, evidence = refresh(store, db, account, event_id, target_id, channel=channel)
        if timings is not None:
            timings.update(
                work_status=evidence,
                tool_ms=(time.perf_counter() - started) * 1000,
                tool_state="saved-status-read",
            )
        return reply, None

    def read_guide(topic):
        with store.db() as db:
            _assert_current(store, db, account, event_id, live)
        passage, source = company_guide.TOPICS[topic]
        if timings is not None:
            timings["company_guide"] = {"version": company_guide.VERSION, "topic": topic, "source": source}
        return passage, None

    def read_conditions(scope):
        with store.db() as db:
            db.execute("BEGIN")
            _assert_current(store, db, account, event_id, live)
            if scope == "link":
                saved = db.execute(
                    "SELECT link FROM company_state WHERE account_id=?", (account_id,)
                ).fetchone()
                link = saved["link"]
                reply = (
                    f"The simulated link is {link}."
                    if link in {"online", "offline"}
                    else "The simulated link hasn't been confirmed."
                )
                evidence = {"source": "company-state", "link": link}
            else:
                reply = "I don't have live weather or sensor readings for this rehearsal."
                evidence = {"source": "bundled-analog-scope", "available": False}
            if timings is not None:
                timings["company_conditions"] = {
                    **evidence,
                    "scope": scope,
                    "version": VERSION,
                    "observed_at": utc(store.clock()),
                }
        return reply, None

    if home_status:
        return read_home(home_status[1].lower())
    with store.db() as db:
        _assert_current(store, db, account, event_id, live)
    if home_recheck and channel == "voice":
        if local_profile:
            return "This profile can read saved drafts here with HOME STATUS.", None
        return (
            "In this private context, say HOME RECHECK and the draft ID once the simulated link is online.",
            None,
        )
    context = binding["context"]
    normalized = text.strip().lower().rstrip(".! ")
    profile = effective_profile(account["preferences"], channel)
    from .profiles import parse_preference_command
    from .company_controls import settings, control_reply, status_text

    controls = settings(store, account_id, context)
    settings_reply = control_reply(binding, account["preferences"], controls)
    if settings_reply:
        if local_profile and binding["command"] == "settings-text-required":
            return "Scheduled check-ins need a connected messaging profile.", None
        return settings_reply, None

    if (
        parse_preference_command(text, account["preferences"], channel=channel) is not None
        or re.fullmatch(r"(?i)(approve|cancel|status)\s+[a-f0-9]{32}", text.strip())
        or is_overview(text)
        or text.upper() in {"START", "STOP"}
    ):
        return None  # Keep the existing authenticated controls and exact approval path.
    if binding["command"] == "off":
        return (
            "Company is off and its check-ins are stopped. You're back in your normal assistant context. Other pending work hasn't been cancelled.",
            None,
        )
    if binding["command"] == "erasure-pending":
        return (
            "That context's erasure is still pending. Resume its local erasure job first; you can use a different context or ordinary assistant work.",
            None,
        )
    if binding["command"] == "on":
        return {
            "butler": "I can keep you company.",
            "robotic": "Company is on.",
            "friend": "I'm here for a chat.",
        }[profile] + (
            f" Context: {context}. {status_text(controls)} Use Remember name: fact to choose what I recall, "
            "Company clear to remove this context, or Company off to return to tasks. "
            "This separates conversation retrieval; it does not hide local audit records."
        ), None
    state = _state(store, account_id)
    if binding["command"] == "resume-superseded":
        return "Human communication still has priority. Send a new Resume company when you're ready.", None
    if binding["command"] == "link-confirmation-superseded":
        return (
            "Check the simulated link, then send Company online again as a fresh link confirmation.",
            None,
        )
    if binding["command"] == "home-review-superseded":
        return (
            "The simulated link needs a fresh review request. Send HOME REVIEW again to review the saved draft.",
            None,
        )
    if binding["command"] in {"mute", "resume"}:
        muted = binding["command"] == "mute"
        if not state["enabled"]:
            return (
                "I'll pause for human communication. Pending work is separate."
                if muted
                else "Media controls are available again. Human communication still takes priority."
            ), None
        return (
            "Company paused for human communication. I haven't contacted anyone or cancelled external work."
            if muted
            else "Company resumed. Human communication still takes priority."
        ), None
    if normalized in _LINK_CONTROLS:
        return (
            f"Analog link is {state['link']} in the simulation. "
            "Home drafts interrupted before dispatch need a fresh exact review. "
            "Check activity for any work already in flight."
        ), None
    if normalized == "company status":
        from .model_readiness import available

        reasoner = _conversation_reasoner(pilot, state)
        conversation = (
            "Open conversation is unavailable. Local activities and drafts are available."
            if reasoner is None or not available(reasoner)
            else "Open conversation uses the configured model when ready."
        )
        home = (
            "Use HOME STATUS <id> for a saved result. Home drafts stay on this device."
            if local_profile
            else "Use HOME STATUS <id> for a saved result. Sending requires HOME REVIEW <id> and exact SMS approval."
        )
        return (
            f"Context: {context}. Analog link: {state['link']}. Company {'paused' if state['muted'] else 'on'}. "
            f"{status_text(controls)} Use Company guide for offline procedures. No live mission data. "
            f"{conversation} {home}"
        ), None
    if normalized == "company clear":
        with store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("PRAGMA secure_delete=ON")
            _assert_current(store, db, account, event_id, live)
            from .company_controls import stop as stop_checkins

            stop_checkins(db, account_id, context, source=event_id, now=store.clock())
            # Holds/cancels of business work are separate: refuse erasure during a live review.
            reviews = db.execute(
                "SELECT t.id,t.kind,t.args,t.state,t.stage,t.error,t.result FROM home_drafts d JOIN tasks t ON t.id=d.review_id "
                "AND t.account_id=d.account_id AND t.kind='action' WHERE d.account_id=? AND d.context=? "
                "AND (t.state IN ('proposed','waiting','running','uncertain') "
                "OR (t.state='failed' AND t.stage='issuing'))",
                (account_id, context),
            ).fetchall()
            failed_issuing = {
                row["id"]
                for row in reviews
                if row["state"] == "failed" and not google_write_rate_limited(row)
            }
            if failed_issuing and pilot.local_token_store is not None:
                failed_issuing -= pilot.local_token_store.unsent_operation_ids(
                    account_id, sorted(failed_issuing)
                )
            if failed_issuing or any(row["state"] != "failed" for row in reviews):
                return (
                    "A home draft has pending or uncertain work. Cancel or reconcile that task before clearing this context.",
                    None,
                )
            db.execute("DELETE FROM company_facts WHERE account_id=? AND context=?", (account_id, context))
            db.execute("DELETE FROM home_drafts WHERE account_id=? AND context=?", (account_id, context))
            db.execute("DELETE FROM studio_offline_handoff WHERE account_id=? AND context=?", (account_id, context))
            db.execute("DELETE FROM studio_company_routine WHERE account_id=? AND context=?", (account_id, context))
            db.execute("DELETE FROM studio_company_reflection WHERE account_id=? AND context=?", (account_id, context))
            db.execute(
                "DELETE FROM owner_action_links WHERE account_id=? AND event_id IN "
                "(SELECT event_id FROM company_turns WHERE account_id=? AND context=?)",
                (account_id, account_id, context),
            )
            db.execute(
                "DELETE FROM messages WHERE account_id=? AND event_id IN "
                "(SELECT event_id FROM company_turns WHERE account_id=? AND context=?)",
                (account_id, account_id, context),
            )
            db.execute(
                "UPDATE company_state SET generation=generation+1,enabled=0,selected_at=MAX(COALESCE(selected_at,0),?) "
                "WHERE account_id=?",
                (store.clock(), account_id),
            )
            # Only this erasure acknowledgment survives; other pending responses are stale.
            for target in (event_id, identity(account_id, "conversation", event_id)):
                db.execute(
                    "UPDATE company_turns SET generation=generation+1 WHERE account_id=? AND event_id=?",
                    (account_id, target),
                )
        return (
            "This company context and its local drafts were cleared. Company is off. Local task/audit copies and backups may remain; pending external work is separate.",
            None,
        )
    if normalized == "company erase":
        from .privacy import erase_company

        result = erase_company(
            store, account_id, context, token_store=pilot.local_token_store, event_id=event_id, current=live
        )
        if result["state"] == "complete":
            return (
                "This company's local content was erased, including scoped task/outbox copies. "
                "Company is off. Deduplication metadata remains; external copies and backups aren't erased.",
                None,
            )
        if result["state"] == "awaiting-reconciliation":
            return (
                "Company is off and pending dispatch is fenced. Erasure is incomplete: an external outcome "
                "is uncertain, so its recovery payload is retained. Reconcile the listed tasks in local activity, then resume erasure.",
                None,
            )
        if result["state"] == "storage-cleanup-pending":
            return (
                "Company is off and active content is removed. Erasure is incomplete while a local database "
                "reader prevents storage cleanup. Resume erasure from local account controls.",
                None,
            )
        return (
            "Company is off and local retrieval is cleared. Erasure is incomplete until the local provider "
            "journal can be purged. Resume this erasure from local account controls.",
            None,
        )
    remember = re.fullmatch(r"(?is)remember\s+([^:]{1,80}):\s*(.{1,2000})", text)
    if remember:
        if controls["recall"] == "off":
            return (
                "Recall is off, so I haven't saved that fact. Choose Company recall facts or on first.",
                None,
            )
        with store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            _assert_current(store, db, account, event_id, live)
            db.execute(
                "INSERT INTO company_facts VALUES(?,?,?,?,?,?) ON CONFLICT(account_id,context,name) "
                "DO UPDATE SET content=excluded.content,source=excluded.source,updated=excluded.updated",
                (account_id, context, remember[1].strip(), remember[2].strip(), event_id, store.clock()),
            )
        return (
            f"Remembered in {context} only. Use the same name to correct it, or Company clear to remove this context.",
            None,
        )
    if normalized.startswith("forget "):
        name = text.strip()[7:].strip()
        with store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("PRAGMA secure_delete=ON")
            _assert_current(store, db, account, event_id, live)
            db.execute(
                "DELETE FROM company_facts WHERE account_id=? AND context=? AND name=?",
                (account_id, context, name),
            )
            db.execute(
                "DELETE FROM messages WHERE account_id=? AND event_id IN "
                "(SELECT event_id FROM company_turns WHERE account_id=? AND context=?)",
                (account_id, account_id, context),
            )
            db.execute("UPDATE company_state SET generation=generation+1 WHERE account_id=?", (account_id,))
            for target in (event_id, identity(account_id, "conversation", event_id)):
                db.execute(
                    "UPDATE company_turns SET generation=generation+1 WHERE account_id=? AND event_id=?",
                    (account_id, target),
                )
        return (
            "Removed that fact and cleared this company conversation. Home drafts, authorized work and local audit copies are separate; Company clear removes unreviewed local drafts too.",
            None,
        )
    if text.upper().startswith(_HOME_QUEUE):
        try:
            payload = _payload(text[len(_HOME_QUEUE) :])
        except ValueError:
            return (
                'Use HOME QUEUE {"to":"name@example.com","subject":"...","body":"exact message"}. Nothing was queued or sent.',
                None,
            )
        with store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            _assert_current(store, db, account, event_id, live)
            # Existing text journals and typed voice turns can still be waiting to save.
            draft_id = _save_home_draft(db, account_id, context, event_id, payload, store.clock())
        if draft_id is None:
            return "That local home draft was discarded. Nothing was restored or sent. Create a new draft if needed.", None
        if local_profile:
            return f"Saved home draft {draft_id} on this device.", None
        return (
            f"Saved home draft {draft_id} locally. It has not been sent. HOME REVIEW {draft_id} requests a fresh exact approval.",
            None,
        )
    review = _HOME_REVIEW.fullmatch(text.strip())
    if review:
        if local_profile or "gmail.send" not in pilot.capabilities:
            return "Email sending isn't configured here. The home draft remains local.", None
        with store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            _assert_current(store, db, account, event_id, live)
            draft = db.execute(
                "SELECT * FROM home_drafts WHERE id=? AND account_id=? AND context=?",
                (review[1], account_id, context),
            ).fetchone()
            if not draft or _home_draft_retired(db,account_id,context,review[1]):
                return "That home draft isn't available in this context.", None
            if draft["epoch"] != account["epoch"]:
                return (
                    "Account permission changed after this draft. Queue a new exact draft before review.",
                    None,
                )
            if draft["review_id"] and not _retire_unsent_home_review(
                store, db, account_id, draft, token_store=pilot.local_token_store
            ):
                return (
                    f"This draft already has task {draft['review_id']}. Check its status in activity.",
                    None,
                )
            link = db.execute("SELECT link FROM company_state WHERE account_id=?", (account_id,)).fetchone()
            if not link or link[0] != "online":
                return "The analog link is offline or unknown. The draft remains local awaiting review.", None
            if store.google_connection_change(account_id, _db=db) is not None:
                return (
                    "Google is reconnecting. Your draft is saved locally. Try HOME REVIEW again when it's ready.",
                    None,
                )
            if pilot.local_token_store is not None:
                from .google import GMAIL_READ, GMAIL_SEND

                connection = pilot.local_token_store.status(account_id)
                if not connection["connected"]:
                    return "Connect Gmail before requesting a review. Your draft is saved locally.", None
                if not {GMAIL_READ, GMAIL_SEND} <= set(connection["scopes"]):
                    return (
                        "Gmail needs permission to send and verify this message. Your draft is saved locally.",
                        None,
                    )
            payload = _payload(draft["payload"])
            # An identical draft can be entered independently after a reconnect.
            # Check the saved payload and context even if the earlier approval expired.
            conflicts = db.execute(
                "SELECT d.*,t.state AS task_state,t.stage AS task_stage FROM home_drafts d JOIN tasks t ON t.id=d.review_id "
                "AND t.account_id=d.account_id AND t.kind='action' "
                "WHERE d.account_id=? AND d.context=? AND d.id!=? "
                "AND d.payload=? AND (t.state IN ('proposed','waiting','running','uncertain') "
                "OR (t.state='failed' AND t.stage='issuing')) "
                "ORDER BY (t.state='uncertain' OR t.stage='issuing') DESC",
                (account_id, context, draft["id"], draft["payload"]),
            ).fetchall()
            for conflict in conflicts:
                # An older epoch can supply evidence, since the new draft and approval use the current epoch.
                if _retire_unsent_home_review(
                    store, db, account_id, conflict, token_store=pilot.local_token_store
                ):
                    continue
                if conflict["task_state"] == "uncertain" or conflict["task_stage"] == "issuing":
                    return (
                        "The matching draft's send is unconfirmed. Check its outcome in activity before opening another review.",
                        None,
                    )
                return "A matching draft already has an active review. Check its status in activity.", None
            key = "home:" + draft["id"]
            if draft["review_id"]:
                key += ":after:" + draft["review_id"]
            # Same transaction as draft CAS; no standing grant can skip the exact review.
            action_id = store._enqueue(
                db,
                account_id,
                "action",
                {
                    "name": "gmail.send",
                    "arguments": payload,
                    "approval_required": True,
                    **({"messages_binding": messages_binding} if messages_binding is not None else {}),
                },
                key,
                state="proposed",
            )
            alias(db, account_id, event_id, action_id)
            from .store import review_text
            from .revisions import link_action

            link_action(db, account_id, event_id, action_id)
            db.execute(
                "UPDATE home_drafts SET state='review-proposed',review_id=? WHERE id=?",
                (action_id, draft["id"]),
            )
            exact = review_text(
                "gmail.send", payload, action_id, False, account["preferences"], "owner home draft"
            )
            store._enqueue(db, account_id, "sms", {"body": exact}, key + ":review", parent=action_id)
        transport = "Messages" if messages_binding is not None else "SMS"
        return f"The exact home draft needs a new {transport} approval. It has not been sent.", action_id
    if normalized == "wait":
        return render_event("wait_for_change", preferences=account["preferences"], channel=channel), None
    from .revisions import DROP_CONTROLS, control_name

    if is_ending(text) or control_name(text) in DROP_CONTROLS | {
        "just listen",
        "hold on",
        "give me a second",
        "thanks",
        "thank you",
    }:
        return {
            "butler": "Of course. I'll leave you some space.",
            "robotic": "I'll pause here.",
            "friend": "Okay. I'll leave you some space.",
        }[profile], None
    human_reply = human_contact_reply(text, context)
    if human_reply:
        return human_reply, None
    if state["muted"]:
        return "Company is paused for human communication. Use Resume company when you're ready.", None
    if guide:
        topic = guide[1] or ""
        if topic in company_guide.TOPICS:
            return read_guide(topic)
        topics = ", ".join(company_guide.TOPICS)
        return f"Say Company guide followed by a topic: {topics}.", None
    if _ENVIRONMENT_READ.fullmatch(normalized.rstrip("?").replace("’", "'")):
        return read_conditions("environment")
    if channel == "voice" and normalized == "text me instead":
        return "This private session stays here.", None
    if normalized in {"short routine", "grounding routine"}:
        return (
            "If you'd like, rest your feet, notice three things around you, and take a comfortable breath. You can stop here.",
            None,
        )
    if normalized == "short game":
        return (
            "Let's try a word chain. Start with moon; your next word begins with N. You can stop whenever you like.",
            None,
        )
    from .quick_replies import answer, record_timing

    quick = answer(
        text, account["preferences"], channel=channel, now=store.clock(), timezone_name=account["timezone"]
    )
    if quick is not None:
        record_timing(timings, quick)
        return quick.text, None
    from .company_work_boundary import boundary, record_timing as boundary_timing

    limitation = boundary(text, account["preferences"], channel=channel, local_profile=local_profile)
    if limitation is not None:
        if cancellation is not None:
            cancellation.check()
        with store.db() as db:
            _assert_current(store, db, account, event_id, live)
        boundary_timing(timings, limitation)
        return limitation.text, None
    from .model_readiness import available

    reasoner = _conversation_reasoner(pilot, state)
    if reasoner is None or not available(reasoner):
        if timings is not None:
            timings["model_outcome"] = "unavailable"
        return _LOCAL_FALLBACK, None
    if not store.reserve_reasoning(account_id, event_id, pilot.daily_model_calls):
        raise ProviderError("reasoning-usage-limit")
    history = store.history(account_id, event_id=event_id, for_reasoning=True)
    from .offline_owner import memory_rows

    with store.read_db() as db:
        # The same explicit owner-provenance projection used in offline
        # Company; no unbound saved row can authorize a personal recall.
        facts = [] if controls["recall"] == "off" else memory_rows(db, account_id, context=context)
    kwargs = dict(
        history=history,
        memories=[{"name": "offline-knowledge", "content": KNOWLEDGE}, *facts],
        capabilities=COMPANY_CAPABILITIES,
        now=utc(store.clock()),
        timezone=account["timezone"],
        wording_profile=profile,
        channel=channel,
    )
    kwargs["conversation_mode"] = "company"
    if cancellation is not None:
        kwargs["cancellation"] = cancellation
    started = time.monotonic()
    try:
        plan, usage = reasoner.respond(**kwargs)
    except ProviderError as error:
        limit = error.code == "reasoning-context-limit"
        if error.uncertain or (error.code not in _MODEL_OUTAGES and not limit):
            raise
        if cancellation is not None:
            cancellation.check()
        with store.db() as db:
            _assert_current(store, db, account, event_id, live)
        if timings is not None:
            timings.update(
                model_outcome="context-limit" if limit else "unavailable",
                model_ms=(time.monotonic() - started) * 1000,
            )
        if limit:
            return render_event(
                "model_context_limit", preferences=account["preferences"], channel=channel
            ), None
        return _LOCAL_FALLBACK, None
    elapsed = (time.monotonic() - started) * 1000
    if timings is not None:
        timings["model_ms"] = elapsed
    with store.db() as db:
        _assert_current(store, db, account, event_id, live)
    store.record_usage(
        {"account_id": account_id, "id": event_id},
        "reasoning-tokens",
        units=usage.get("total_tokens"),
        unit="token",
        latency_ms=elapsed,
        outcome="completed",
    )
    from .reply_guard import home_write_request, present

    selection = plan.get("action")
    if selection == {"name": HOME_STATUS_TOOL, "arguments": {}}:
        write = home_write_request(text)
        if write:
            if timings is not None:
                timings["home_status_guard"] = "write-request"
            from .company_work_boundary import home_guidance

            return home_guidance(write, local_profile=local_profile), None
        return read_home()
    if (
        isinstance(selection, dict)
        and selection.keys() == {"name", "arguments"}
        and isinstance(selection["arguments"], dict)
    ):
        name = selection["name"]
        arguments = selection["arguments"]
        if name == company_guide.TOOL and arguments.keys() == {"topic"}:
            topic = arguments["topic"]
            if isinstance(topic, str) and topic in company_guide.TOPICS:
                return read_guide(topic)
        if name == CONDITIONS_TOOL and arguments.keys() == {"scope"}:
            scope = arguments["scope"]
            if isinstance(scope, str) and scope in _CONDITION_SCOPES:
                return read_conditions(scope)
    # Company has no execution path for a model proposal.
    if selection is not None:
        return (
            "For that work, use Company off and make the request in your normal assistant context. Nothing has run.",
            None,
        )
    guarded = present(
        plan.get("reply"),
        account["preferences"],
        channel=channel,
        user_text=text,
        company=True,
        company_history=history,
        company_facts=facts,
    )
    if timings is not None:
        timings["model_guard"] = guarded.evidence
        if channel == "voice" and guarded.reason is None:
            timings["apply_pronunciations"] = True
    return guarded.text, None


def _conversation_reasoner(pilot, state):
    reasoner = pilot.reasoner
    if state["link"] == "offline" and not _loopback(getattr(reasoner, "endpoint", None)):
        return None
    return reasoner


def _loopback(endpoint):
    from urllib.parse import urlsplit

    try:
        url = urlsplit(endpoint) if isinstance(endpoint, str) else None
        return bool(
            url
            and url.scheme == "http"
            and url.hostname in {"127.0.0.1", "localhost", "::1"}
            and not url.username
            and not url.password
        )
    except ValueError:
        return False
