"""Normal Studio owner-authored local plaintext email draft shelf; no provider draft."""

import json
import secrets
import time
from hashlib import sha256

from .contracts import ProviderError
from .google import GMAIL_READ, GMAIL_SEND, GoogleConnector, CAPABILITIES, validate_mail_destination
from .policy import owner_mail_literals
from .privacy import blocked
from .store import encode, _action_digest, utc
from .studio_calendar_offer import _ERRORS, _ID, _DIGEST, _match, _source_row, _hash

PREFIX = "Review saved local email draft from exact form "
VERSION = "studio-mail-draft-v1"
OP = "gmail.send"
MAX = 50
_SCHEMA = """CREATE TABLE IF NOT EXISTS studio_mail_drafts (
 id TEXT PRIMARY KEY, account_id TEXT NOT NULL REFERENCES accounts(id), route_digest TEXT NOT NULL,
 source_action_id TEXT NOT NULL UNIQUE REFERENCES tasks(id), source_digest TEXT NOT NULL, source_event_id TEXT NOT NULL,
 revision INTEGER NOT NULL, payload TEXT, created REAL NOT NULL, updated REAL NOT NULL,
 review_action_id TEXT REFERENCES tasks(id), review_event_id TEXT, deleted_at REAL,
 CHECK(revision>0), CHECK((payload IS NULL)=(deleted_at IS NOT NULL)))"""


def initialize(db):
    db.execute(_SCHEMA)
    db.execute("""CREATE TRIGGER IF NOT EXISTS studio_mail_draft_route_retire AFTER UPDATE OF owner,number,provider_account,sms_provider,enabled,provisioned ON accounts
    WHEN OLD.owner IS NOT NEW.owner OR OLD.number IS NOT NEW.number OR OLD.provider_account IS NOT NEW.provider_account OR OLD.sms_provider IS NOT NEW.sms_provider OR NEW.enabled=0 OR NEW.provisioned=0
    BEGIN UPDATE studio_mail_drafts SET payload=NULL,deleted_at=updated,revision=revision+1 WHERE account_id=NEW.id AND payload IS NOT NULL; END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS studio_mail_draft_privacy_retire AFTER INSERT ON privacy_items
    BEGIN UPDATE studio_mail_drafts SET payload=NULL,deleted_at=updated,revision=revision+1 WHERE account_id=NEW.account_id AND payload IS NOT NULL AND (source_action_id=NEW.item_id OR source_event_id=NEW.item_id OR review_action_id=NEW.item_id OR review_event_id=NEW.item_id); END""")


def _exists(db):
    return bool(
        db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='studio_mail_drafts'").fetchone()
    )


def _payload(value):
    from .engine import validate_arguments

    validate_arguments(CAPABILITIES[OP]["parameters"], value)
    validate_mail_destination(OP, value)
    if (
        len(OP + encode(value)) > 1000
        or not value["body"].strip()
        or not value["subject"].strip()
        or any(ord(c) < 32 or ord(c) == 127 for c in value["subject"])
        or any(ord(c) < 32 and c not in "\n\r\t" or ord(c) == 127 for c in value["body"])
    ):
        raise ValueError()
    GoogleConnector._address(value["to"])
    value["body"].encode("utf8")
    value["subject"].encode("utf8")
    return {k: value[k] for k in ("to", "subject", "body")}


def _route(db, owner):
    row = db.execute(
        "SELECT owner,number,provider_account,sms_provider,enabled,provisioned FROM accounts WHERE id=? AND enabled=1 AND provisioned=1 AND sms_provider!='local'",
        (owner,),
    ).fetchone()
    return (
        _hash([owner, row["owner"], row["number"], row["provider_account"], row["sms_provider"]])
        if row
        else None
    )


def _scope(session, db, scope, generation):
    from .studio_tasks_create import _normal_scope

    return bool(
        session
        and not session.owner_offline
        and session.local_review_enabled
        and session._carrier_live is None
        and not session.crew_profile
        and type(generation) is int
        and generation == session.generation
        and not session.busy
        and session.listening_context is None
        and _normal_scope(session, db, scope)
        and db.execute(
            "SELECT 1 FROM studio_session_origins WHERE session_id=? AND mode='normal'", (session.id,)
        ).fetchone()
    )


def grant_ready(pilot, owner):
    try:
        if (
            pilot.owner_offline
            or pilot.connector is None
            or pilot.local_token_store is None
            or OP not in pilot.capabilities
            or pilot.store.google_connection_change(owner) is not None
        ):
            return False
        status = pilot.local_token_store.status(owner, timeout=0.05)
        return status.get("connected") is True and {GMAIL_READ, GMAIL_SEND} <= set(status.get("scopes", []))
    except _ERRORS:
        return False


def _source_task(session, db, action, digest):
    from .local_review import _row

    t = _row(session, db, action, require_turn=True)
    if (
        not t
        or t["state"] != "proposed"
        or t["stage"] != "ready"
        or t["action_digest"] != digest
        or t["expires"] <= session.store.clock()
        or t["approval_binding"] is not None
    ):
        return None
    env = t["args"]
    if (
        set(env) != {"name", "arguments", "approval_required", "local_review", "mail_literal"}
        or env["name"] != OP
        or env["approval_required"] is not True
    ):
        return None
    literal = env["mail_literal"]
    marker = env["local_review"]
    owner = session.account_id
    source = db.execute(
        "SELECT content FROM messages WHERE account_id=? AND event_id=? AND role='user'",
        (owner, marker["event_id"]),
    ).fetchone()
    if (
        not source
        or owner_mail_literals(source[0]) != env["arguments"]
        or literal
        != {
            "source_digest": sha256(source[0].encode()).hexdigest(),
            "payload_digest": sha256(encode(env["arguments"]).encode()).hexdigest(),
        }
    ):
        return None
    if blocked(db, owner, action) or blocked(db, owner, marker["event_id"]):
        return None
    _payload(env["arguments"])
    return t


def save_offer(session, db, task):
    try:
        if task["args"].get("name") != OP or not _scope(
            session, db, session.context_generation(db), session.generation
        ):
            return False
        return _source_task(session, db, task["id"], task["action_digest"]) is not None
    except _ERRORS:
        return False


def _status(db, row):
    if row["review_action_id"] is None:
        return "draft"
    t = db.execute(
        "SELECT state,stage,args,action_digest,result FROM tasks WHERE id=? AND account_id=?",
        (row["review_action_id"], row["account_id"]),
    ).fetchone()
    if not t:
        return "uncertain"
    try:
        env = json.loads(t["args"])
        m = env["draft_send_source"]
        if (
            m["draft_id"] != row["id"]
            or m["revision"] != row["revision"]
            or env["arguments"] != json.loads(row["payload"])
            or t["action_digest"] != _action_digest(row["account_id"], row["review_action_id"], env)
        ):
            return "uncertain"
    except _ERRORS:
        return "uncertain"
    if t["state"] == "verified":
        from .revisions import receipt_matches

        try:
            result = json.loads(t["result"])
            audits = db.execute(
                "SELECT detail FROM activity WHERE account_id=? AND task_id=? AND event='verified'",
                (row["account_id"], row["review_action_id"]),
            ).fetchall()
            valid = (
                receipt_matches({"args": env}, result)
                and len(audits) == 1
                and audits[0]["detail"] == encode({"error": None})
            )
            return "sent" if valid else "uncertain"
        except _ERRORS:
            return "uncertain"
    if t["state"] in {"proposed", "waiting", "running"}:
        return "review-pending"
    if t["state"] == "uncertain" or t["stage"] == "issuing":
        return "uncertain"
    if t["state"] in {"cancelled", "failed"} and t["stage"] == "ready":
        return "draft"
    return "uncertain"


def _digest(row):
    return _hash(
        [
            VERSION,
            row["id"],
            row["account_id"],
            row["route_digest"],
            row["revision"],
            row["payload"],
            row["source_action_id"],
            row["source_digest"],
            row["created"],
            row["updated"],
        ]
    )


def _row(db, owner, id):
    if not _exists(db) or not _match(_ID, id):
        return None
    row = db.execute(
        "SELECT * FROM studio_mail_drafts WHERE id=? AND account_id=? AND payload IS NOT NULL", (id, owner)
    ).fetchone()
    if (
        not row
        or row["route_digest"] != _route(db, owner)
        or any(
            blocked(db, owner, value)
            for value in (
                row["source_action_id"],
                row["source_event_id"],
                row["review_action_id"],
                row["review_event_id"],
            )
            if value
        )
    ):
        return None
    source = db.execute(
        "SELECT state,stage,action_digest,error FROM tasks WHERE id=? AND account_id=?",
        (row["source_action_id"], owner),
    ).fetchone()
    if (
        not source
        or source["state"] != "cancelled"
        or source["stage"] != "ready"
        or source["action_digest"] != row["source_digest"]
        or source["error"] != "saved-as-local-draft"
    ):
        return None
    _payload(json.loads(row["payload"]))
    return row


def _public(db, row):
    return {
        "id": row["id"],
        "digest": _digest(row),
        "revision": row["revision"],
        "payload": _payload(json.loads(row["payload"])),
        "created_at": utc(row["created"]),
        "updated_at": utc(row["updated"]),
        "status": _status(db, row),
        "review_action_id": row["review_action_id"],
    }


def browse(session, scope, generation):
    try:
        with session.lock, session.store.read_db(timeout=0.05) as db:
            if not _scope(session, db, scope, generation):
                return None
            if not _exists(db):
                return {
                    "drafts": [],
                    "gmail_review_available": grant_ready(session.pilot, session.account_id),
                }
            rows = db.execute(
                "SELECT id FROM studio_mail_drafts WHERE account_id=? AND payload IS NOT NULL ORDER BY updated DESC,id LIMIT ?",
                (session.account_id, MAX + 1),
            ).fetchall()
            if len(rows) > MAX:
                return None
            drafts = []
            for item in rows:
                row = _row(db, session.account_id, item["id"])
                if row:
                    drafts.append(_public(db, row))
            return {
                "drafts": drafts,
                "gmail_review_available": grant_ready(session.pilot, session.account_id),
            }
    except _ERRORS:
        return None


def save(session, scope, generation, action, digest):
    try:
        with session.lock, session.store.db(timeout=0.05) as db:
            db.execute("BEGIN IMMEDIATE")
            if (
                not _scope(session, db, scope, generation)
                or not _match(_ID, action)
                or not _match(_DIGEST, digest)
            ):
                return None
            owner = session.account_id
            initialize(db)
            existing = db.execute(
                "SELECT id,source_digest FROM studio_mail_drafts WHERE source_action_id=? AND account_id=?",
                (action, owner),
            ).fetchone()
            if existing:
                row = _row(db, owner, existing["id"])
                return _public(db, row) if row and existing["source_digest"] == digest else None
            if getattr(session, "_local_review_offer", None) != (action, digest):
                return None
            t = _source_task(session, db, action, digest)
            if (
                not t
                or db.execute(
                    "SELECT count(*) FROM studio_mail_drafts WHERE account_id=? AND payload IS NOT NULL",
                    (owner,),
                ).fetchone()[0]
                >= MAX
            ):
                return None
            if not session.store._cancel(db, owner, action):
                raise ProviderError("draft-source-changed")
            changed = db.execute(
                "UPDATE tasks SET error='saved-as-local-draft',approved_until=NULL WHERE id=? AND account_id=? AND state='cancelled' AND stage='ready' AND action_digest=?",
                (action, owner, digest),
            ).rowcount
            if changed != 1:
                raise ProviderError("draft-source-changed")
            id = secrets.token_hex(16)
            now = session.store.clock()
            env = t["args"]
            db.execute(
                "INSERT INTO studio_mail_drafts(id,account_id,route_digest,source_action_id,source_digest,source_event_id,revision,payload,created,updated) VALUES(?,?,?,?,?,?,1,?,?,?)",
                (
                    id,
                    owner,
                    _route(db, owner),
                    action,
                    digest,
                    env["local_review"]["event_id"],
                    encode(_payload(env["arguments"])),
                    now,
                    now,
                ),
            )
            db.execute(
                "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,'saved-local-email-draft',?,?)",
                (owner, action, encode({"draft_id": id}), now),
            )
            row = _row(db, owner, id)
            if not row:
                raise ProviderError("draft-save-unverified")
            value = _public(db, row)
        with session.lock:
            if getattr(session, "_local_review_offer", None) == (action, digest):
                session._local_review_offer = None
        return value
    except _ERRORS:
        return None


def change(session, scope, generation, id, digest, payload=None, *, delete=False):
    try:
        with session.lock, session.store.db(timeout=0.05) as db:
            db.execute("BEGIN IMMEDIATE")
            if (
                not _scope(session, db, scope, generation)
                or not _match(_ID, id)
                or not _match(_DIGEST, digest)
            ):
                return None
            owner = session.account_id
            row = _row(db, owner, id)
            if not row or _digest(row) != digest:
                return None
            status = _status(db, row)
            if status == "review-pending" or not delete and status != "draft":
                return None
            now = session.store.clock()
            if delete:
                if payload is not None:
                    return None
                changed = db.execute(
                    "UPDATE studio_mail_drafts SET payload=NULL,deleted_at=?,updated=?,revision=revision+1 WHERE id=? AND account_id=? AND revision=? AND payload IS NOT NULL",
                    (now, now, id, owner, row["revision"]),
                ).rowcount
                return {"deleted": True, "id": id} if changed == 1 else None
            value = encode(_payload(payload))
            if value == row["payload"]:
                return _public(db, row)
            changed = db.execute(
                "UPDATE studio_mail_drafts SET payload=?,updated=?,revision=revision+1,review_action_id=NULL,review_event_id=NULL WHERE id=? AND account_id=? AND revision=? AND payload IS NOT NULL",
                (value, now, id, owner, row["revision"]),
            ).rowcount
            result = _row(db, owner, id)
            if changed != 1 or not result:
                raise ProviderError("draft-edit-unverified")
            return _public(db, result)
    except _ERRORS:
        return None


def recognizes(text):
    return type(text) is str and (text == PREFIX.rstrip() or text.startswith(PREFIX))


def command(id, digest):
    if not _match(_ID, id) or not _match(_DIGEST, digest):
        raise ProviderError("draft-review-invalid")
    return PREFIX + json.dumps({"draft_id": id, "draft_digest": digest}, separators=(",", ":"))


def parse(text):
    if not recognizes(text) or len(text) > 200:
        raise ProviderError("draft-review-invalid")
    value = json.loads(text[len(PREFIX) :])
    if type(value) is not dict or command(value["draft_id"], value["draft_digest"]) != text:
        raise ProviderError("draft-review-invalid")
    return value


def proof(db, owner, event, now, *, action=None):
    turn = _source_row(db, owner, event)
    if (
        not turn
        or turn["created"] > now
        or not db.execute(
            "SELECT 1 FROM local_voice_sessions s JOIN studio_session_origins o ON o.session_id=s.id WHERE s.id=? AND s.account_id=? AND s.expires>? AND o.mode='normal'",
            (turn["session_id"], owner, now),
        ).fetchone()
    ):
        raise ProviderError("draft-review-unavailable")
    form = parse(turn["content"])
    row = _row(db, owner, form["draft_id"])
    if not row or _digest(row) != form["draft_digest"] or now >= turn["created"] + 900:
        raise ProviderError("draft-review-unavailable")
    if action is None:
        if _status(db, row) != "draft":
            raise ProviderError("draft-review-unavailable")
    elif row["review_action_id"] != action or row["review_event_id"] != event:
        raise ProviderError("draft-review-unavailable")
    return _payload(json.loads(row["payload"])), {
        "version": VERSION,
        "draft_id": row["id"],
        "draft_digest": _digest(row),
        "revision": row["revision"],
        "source_event_id": event,
        "expires_at": turn["created"] + 900,
    }


def source_current(db, owner, event, name, args, metadata, now, *, action=None):
    try:
        return (
            name == OP
            and type(metadata) is dict
            and proof(db, owner, event, now, action=action) == (args, metadata)
        )
    except _ERRORS:
        return False


def link_review(db, owner, event, action, metadata):
    row = _row(db, owner, metadata["draft_id"])
    if not row or _digest(row) != metadata["draft_digest"] or _status(db, row) != "draft":
        raise ProviderError("draft-review-unavailable")
    changed = db.execute(
        "UPDATE studio_mail_drafts SET review_action_id=?,review_event_id=? WHERE id=? AND account_id=? AND revision=? AND payload IS NOT NULL",
        (action, event, row["id"], owner, row["revision"]),
    ).rowcount
    if changed != 1:
        raise ProviderError("draft-review-unavailable")


def respond_exact(session, account, text, event, current, *, timings=None):
    if not recognizes(text):
        return None
    if not session or not current() or not grant_ready(session.pilot, session.account_id):
        return (
            "Your local draft stays saved. Connect Gmail before requesting a fresh exact review; nothing was sent.",
            None,
        )
    from .studio_tasks_create import _normal_scope
    from .voice_conversation import _propose_review

    store, owner = session.store, session.account_id
    try:
        with store.read_db() as db:
            scope = session.context_generation(db)
            if not _normal_scope(session, db, scope):
                raise ValueError()
            args, meta = proof(db, owner, event, store.clock())
    except _ERRORS:
        return (
            "That exact draft changed or has an existing review or outcome. Open Email drafts again; nothing was sent.",
            None,
        )

    def exact_current():
        if not current() or not grant_ready(session.pilot, owner):
            return False
        with store.read_db() as db:
            return _normal_scope(session, db, scope) and source_current(
                db, owner, event, OP, args, meta, store.clock()
            )

    begun = time.monotonic()
    a, route = _propose_review(
        session.pilot,
        account,
        event,
        OP,
        args,
        current=exact_current,
        local_review=True,
        draft_send_source=meta,
    )
    if timings is not None:
        timings.update(
            model_ms=0.0,
            proposal_ms=(time.monotonic() - begun) * 1000,
            planning_path="saved-local-email-draft-review",
            tool_state="not-dispatched",
        )
    if not a or route != "LOCAL":
        return "The exact draft review is unavailable; nothing was sent.", None
    return "Review the exact recipient, subject and message. Your draft has not been sent.", a
