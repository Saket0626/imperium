"""Apply an authenticated owner text to its explicitly opened desktop workspace."""

import hashlib
import re
import secrets

from .signup_workspace import CREATE, NAMED, COUNT, HISTORY, UNDO, Workspace, eligible


def respond(store, task):
    text = task["args"]["text"].strip().rstrip(".!?").strip()
    named = NAMED.fullmatch(text)
    create = CREATE.fullmatch(text)
    pairing = re.fullmatch(r"link workspace ([0-9a-f]{16})", text, re.I)
    from . import site_phone
    chat_page = site_phone.OPEN.fullmatch(text) or site_phone.COMMAND.fullmatch(text)
    if not create and not pairing and not chat_page:
        if not named:
            return None
        instruction = named[2].casefold()
        if not (
            COUNT.fullmatch(instruction)
            or UNDO.fullmatch(instruction)
            or HISTORY.fullmatch(instruction)
            or instruction in ("show details", "status")
            or re.match(
                r"(cap (it|this|signups|registrations) at|set (the )?(date|venue|capacity|limit) to|"
                r"move (it|the event) to|make (it|the page) (dark|light)(er)?|switch to (dark|light)|"
                r"limit (it|signups) to)\b",
                instruction,
            )
        ):
            return None
    account = task["account_id"]
    event = task["args"]["event_id"]
    with store.db() as db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='signup_link'").fetchone():
            return None
        owner = eligible(db, account)
        if not owner or task["args"].get("messages_binding") is not None or not store.current(task, _db=db):
            return None
        link = db.execute(
            "SELECT * FROM signup_link WHERE account_id=? AND epoch=?", (account, owner[0])
        ).fetchone()
        source = db.execute(
            "SELECT m.id,r.bandwidth_created_at AS sent FROM messages m JOIN receipts r "
            "ON r.account_id=m.account_id AND r.event_id=m.event_id WHERE m.account_id=? AND m.event_id=? "
            "AND m.role='user' AND r.bandwidth_created_at IS NOT NULL",
            (account, event),
        ).fetchone()
        if not source:
            return None
        if pairing:
            proof = db.execute("SELECT * FROM signup_pairing WHERE account_id=?", (account,)).fetchone()
            digest = hashlib.sha256(pairing[1].lower().encode("ascii")).hexdigest()
            valid = (
                proof
                and proof["epoch"] == owner[0]
                and proof["completed"] is None
                and proof["began"] <= source["sent"]
                and store.clock() < proof["expires"]
                and secrets.compare_digest(proof["digest"], digest)
            )
            if valid:
                scope = link["scope"] if link else secrets.token_hex(16)
                db.execute("UPDATE signup_pairing SET completed=? WHERE account_id=?", (scope, account))
                reply = "Phone confirmed. The open desktop app can finish pairing."
            else:
                reply = "That workspace pairing request is unavailable. Start a fresh one on desktop."
            if not store.finish(task, "verified", result={"reply": reply}, reply=reply, _db=db):
                db.rollback()
            return True
        if not link:
            return None
        if not link["sms_enabled"]:
            msg = "Phone access to this workspace is paused."
            store.finish(task, "verified", result={"reply": msg}, reply=msg, _db=db)
            return True

        def finish(reply, grant=None):
            presentation = {"signup_source": source["id"]}
            if grant:
                presentation["site_phone_grant"] = grant
            if not store.finish(
                task, "verified", result={"reply": reply, "presentation": presentation}, reply=reply, _db=db
            ):
                db.rollback()
            return True

        if source["id"] <= link["floor"] or source["sent"] < link["began"]:
            return finish("That request predates this workspace connection. Please send a fresh request.")
        scope = link["scope"]
        prior = db.execute(
            "SELECT reply FROM signup_processed WHERE scope=? AND message_id=?", (scope, source["id"])
        ).fetchone()
        if prior:
            if chat_page:
                return finish("That page request was already handled. Send a fresh request for its current version.")
            return finish(prior[0])
        newer = db.execute(
            "SELECT 1 FROM signup_processed WHERE scope=? AND "
            "(sent_at>? OR (sent_at=? AND message_id>?)) LIMIT 1",
            (scope, source["sent"], source["sent"], source["id"]),
        ).fetchone()
        if newer:
            return finish(
                "A newer workspace text has already been handled. Send a fresh request for the current page."
            )
        if chat_page:
            answer = site_phone.apply(db,account,owner[0],text,source["sent"],store.clock())
            if answer is not None:
                reply,grant = answer
                db.execute("INSERT INTO signup_processed VALUES(?,?,?,?)",(scope, source["id"],source["sent"],reply))
                return finish(reply,grant)
            if not named:
                return None
        workspace = Workspace(store.path, account=account, scope=scope)
        resolved = None
        if named:
            matches = db.execute(
                "SELECT id FROM project WHERE scope=? AND (title=? COLLATE NOCASE OR id=?)",
                (scope, named[1], named[1]),
            ).fetchall()
            if len(matches) == 1:
                resolved = workspace._get(db, matches[0][0])
                seen = db.execute(
                    "SELECT revision FROM signup_sms_seen WHERE scope=? AND project_id=?",
                    (scope, matches[0][0]),
                ).fetchone()
                expected = seen[0] if seen else -1
            else:
                expected = None
        else:
            expected = None
        confirms_state = bool(
            named and (named[2].casefold() in ("show details", "status") or HISTORY.fullmatch(named[2]))
        )
        is_count = bool(named and COUNT.fullmatch(named[2]))
        if resolved and not confirms_state and not is_count and resolved["revision"] != expected:
            reply = f'The page has changed. Text "For {named[1]}, show details" before editing.'
        else:
            pid, reply = workspace.apply(db, None, text, expected_revision=expected, source="owner text")
            if pid and not is_count:
                row = workspace._get(db, pid)
                db.execute(
                    "INSERT OR REPLACE INTO signup_sms_seen VALUES(?,?,?)", (scope, pid, row["revision"])
                )
        db.execute(
            "INSERT INTO signup_processed VALUES(?,?,?,?)", (scope, source["id"], source["sent"], reply)
        )
        return finish(reply)
