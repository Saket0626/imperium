"""Opt-in, expiring access to one chat site for an already paired owner phone."""

import hashlib
import hmac
import json
import os
import re
import secrets
from urllib.parse import urlsplit

from .site_chat import edit_event, render_body, words
from .signup_workspace import eligible

SCHEMA = """CREATE TABLE IF NOT EXISTS chat_site_phone(
 account TEXT NOT NULL REFERENCES accounts(id),epoch INTEGER NOT NULL,project TEXT NOT NULL,
 pairing TEXT NOT NULL,pair_began REAL NOT NULL,scope INTEGER NOT NULL,grant_id TEXT NOT NULL,secret TEXT NOT NULL,
 began REAL NOT NULL,expires REAL NOT NULL,seen INTEGER, PRIMARY KEY(account,epoch,project))"""

COMMAND = re.compile(r"^for (.{1,100}?) (?:page|site),\s*(.+)$", re.I)
OPEN = re.compile(r"^(?:open|show)(?: me)? (?:the |my )?(.{1,100}?) (?:page|site)$", re.I)


def origin():
    value = os.environ.get("VANCE_SITE_PREVIEW_ORIGIN", "")
    if len(value) > 58 or not re.fullmatch(r"https://[a-z0-9-]+(?:\.[a-z0-9-]+)+", value):
        return ""
    return value


def active(db, account, grant, now):
    return db.execute(
        """SELECT g.* FROM chat_site_phone g JOIN signup_link l ON
        l.account_id=g.account AND l.epoch=g.epoch AND l.scope=g.pairing AND l.began=g.pair_began
        JOIN accounts a ON a.id=g.account AND a.epoch=g.epoch
        LEFT JOIN company_state c ON c.account_id=g.account
        WHERE g.account=? AND g.grant_id=? AND g.expires>? AND l.sms_enabled=1
        AND a.enabled=1 AND a.provisioned=1 AND a.sms_provider='bandwidth'
        AND COALESCE(c.enabled,0)=0 AND COALESCE(c.muted,0)=0 AND COALESCE(c.generation,0)=g.scope""",
        (account, grant, now),
    ).fetchone()


def share(session, scope, project, title, enabled, generation):
    with session.lock, session.store.db() as db:
        db.execute("BEGIN IMMEDIATE")
        if not session.site_chat.allowed(db, scope) or not session.current(generation):
            return "The session changed before phone access was updated."
        db.execute(SCHEMA)
        args = (session.account_id, session.epoch, project)
        if not enabled:
            db.execute("DELETE FROM chat_site_phone WHERE account=? AND epoch=? AND project=?", args)
            return "Phone access to this page is off."
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='signup_link'").fetchone():
            return "Pair your owner phone in the Everyday signup workspace first."
        link = db.execute(
            "SELECT scope,began FROM signup_link WHERE account_id=? AND epoch=? AND sms_enabled=1", args[:2]
        ).fetchone()
        if not link or not eligible(db, session.account_id):
            return "Pair your owner phone in the Everyday signup workspace first."
        now = session.store.clock()
        db.execute(
            "INSERT OR REPLACE INTO chat_site_phone VALUES(?,?,?,?,?,?,?,?,?,?,NULL)",
            (*args, link[0], link[1], scope, secrets.token_hex(16), secrets.token_hex(32), now, now + 3600),
        )
        return (
            "Your paired phone has one hour of access. Text “open the "
            + title
            + " page”. "
            + (
                "Anyone with its preview link can view until access expires."
                if origin()
                else "SMS can show details. A phone-viewable HTTPS address is not configured."
            )
        )


def token(grant):
    return hashlib.sha256(("site-preview/" + grant["secret"]).encode()).hexdigest()[:32]


def apply(db, account, epoch, text, sent, now):
    """Runs inside the authenticated carrier's replay/ordering transaction."""
    read = OPEN.fullmatch(text)
    edit = COMMAND.fullmatch(text)
    if not read and not edit:
        return None
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='chat_site_phone'").fetchone():
        return None
    requested = words((read or edit)[1])
    rows = db.execute(
        """SELECT v.*,g.grant_id FROM chat_site_versions v JOIN chat_site_phone g
        ON g.account=v.account AND g.epoch=v.epoch AND g.project=v.project
        WHERE v.account=? AND v.epoch=? AND rev=(SELECT max(rev) FROM chat_site_versions x
        WHERE x.account=v.account AND x.epoch=v.epoch AND x.project=v.project)""",
        (account, epoch),
    )
    matches = []
    for row in rows:
        grant = active(db, account, row["grant_id"], now)
        if (
            grant
            and sent >= grant["began"]
            and requested
            and all(w in words(row["title"]) for w in requested)
        ):
            matches.append((row, grant))
    if len(matches) != 1:
        return "I couldn’t identify one phone-shared page with that name.", None
    row, grant = matches[0]
    body = json.loads(row["body"])
    revision = row["rev"]
    if edit:
        if grant["seen"] != revision:
            return "The page changed. Open it by text before editing.", grant["grant_id"]
        if not body.get("event"):
            return "This page supports wording edits in Studio chat.", grant["grant_id"]
        try:
            edit_event(body, row["title"], edit[2])
        except ValueError:
            return "Specify a date, start time, venue, parking directions or section order.", grant[
                "grant_id"
            ]
        if body == json.loads(row["body"]):
            return "That edit left the page unchanged.", grant["grant_id"]
        db.execute(
            "INSERT INTO chat_site_versions VALUES(?,?,?,?,?,?,?)",
            (account, epoch, row["project"], revision + 1, revision, row["title"], json.dumps(body)),
        )
        revision += 1
    db.execute("UPDATE chat_site_phone SET seen=? WHERE grant_id=?", (revision, grant["grant_id"]))
    address = origin()
    reply = f"{row['title']}, version {revision}. " + body["doc"]["intro"]
    if address and read:
        # Send one intact ASCII link even when the event title needs Unicode segmentation.
        reply = f"{address}/p/{row['project']}/{token(grant)}"
    return reply, grant["grant_id"]


def public_page(store, path):
    match = re.fullmatch(r"/p/([0-9a-f]{32})/([0-9a-f]{32})", path)
    if not match:
        return None
    with store.read_db() as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='chat_site_phone'").fetchone():
            return None
        candidates = db.execute("SELECT account,grant_id FROM chat_site_phone WHERE project=?", (match[1],))
        for account, grant_id in candidates:
            grant = active(db, account, grant_id, store.clock())
            if grant and hmac.compare_digest(match[2], token(grant)):
                row = db.execute(
                    "SELECT body FROM chat_site_versions WHERE account=? AND epoch=? AND project=? ORDER BY rev DESC LIMIT 1",
                    (account, grant["epoch"], match[1]),
                ).fetchone()
                if row:
                    return render_body(json.loads(row[0]))
    return None


class Reader:
    """Only this read-only WSGI application belongs behind the phone preview HTTPS origin."""

    def __init__(self, store):
        self.store = store

    def __call__(self, environ, start_response):
        allowed = (
            origin()
            and environ.get("HTTP_HOST") == urlsplit(origin()).netloc
            and environ.get("REQUEST_METHOD") == "GET"
            and not environ.get("QUERY_STRING")
        )
        page = public_page(self.store, environ.get("PATH_INFO", "")) if allowed else None
        raw = (page or "This preview is unavailable.").encode()
        start_response(
            "200 OK" if page else "404 Not Found",
            [
                ("Content-Type", "text/html; charset=utf-8"),
                ("Cache-Control", "no-store"),
                ("Content-Length", str(len(raw))),
                ("Referrer-Policy", "no-referrer"),
                ("X-Content-Type-Options", "nosniff"),
                ("Content-Security-Policy", "sandbox allow-scripts allow-downloads; frame-ancestors 'none'"),
            ],
        )
        return [raw]
