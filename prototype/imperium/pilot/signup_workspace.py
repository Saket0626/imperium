"""Durable, private signup projects shared by the approved text and desktop entry points."""

from contextlib import contextmanager
from datetime import date
import hashlib
import json
from pathlib import Path
import re
import secrets
import sqlite3
import time
import uuid


CREATE = re.compile(
    r"(?:please\s+)?(?:build|create|make|start)\s+(?:me\s+)?(?:a\s+)?"
    r"(?:sign[ -]?up|registration|rsvp)\s+(?:page|site|website)"
    r"(?:\s+(?:for|called|named)\s+(.{1,100}))?",
    re.I,
)
NAMED = re.compile(r"for\s+(.{1,100}?),\s*(.{1,800})", re.I)
COUNT = re.compile(
    r"(?:how many (?:people |cars )?(?:signed up|registered)|(?:show|get) (?:the )?signup count)", re.I
)
CAPACITY = re.compile(
    r"(?:cap (?:it|this|signups|registrations) at|set (?:the )?(?:capacity|limit) to|"
    r"limit (?:it|signups) to)\s+(\d{1,6})(?:\s+(?:people|cars|places|spots))?",
    re.I,
)
THEME = re.compile(r"(?:make (?:it|the page) |switch to )(dark(?:er)?|light(?:er)?)(?: mode)?", re.I)
DATE = re.compile(r"(?:move (?:it|the event) to|set (?:the )?date to)\s+(.+)", re.I)
VENUE = re.compile(r"set (?:the )?venue to (.{1,120})", re.I)
UNDO = re.compile(r"undo (?:the |my )?last (?:edit|change)", re.I)
HISTORY = re.compile(r"(?:what changed|show (?:the )?(?:last change|edit history))", re.I)
FIELDS = ("capacity", "theme", "event_date", "venue")
STALE_EDIT = "Another edit arrived. Review the current revision and send your change again."
SCHEMA = (
    "CREATE TABLE IF NOT EXISTS project (id TEXT PRIMARY KEY, title TEXT NOT NULL, capacity INTEGER,"
    " theme TEXT NOT NULL DEFAULT 'light', revision INTEGER NOT NULL DEFAULT 1)",
    "CREATE TABLE IF NOT EXISTS registration (project_id TEXT NOT NULL REFERENCES project(id),"
    " submission TEXT NOT NULL, name TEXT NOT NULL, PRIMARY KEY (project_id, submission))",
    "CREATE TABLE IF NOT EXISTS signup_history (project_id TEXT NOT NULL REFERENCES project(id),"
    " revision INTEGER NOT NULL, before_json TEXT NOT NULL, after_json TEXT NOT NULL,"
    " source TEXT NOT NULL, undo_of INTEGER, PRIMARY KEY(project_id,revision))",
    "CREATE TABLE IF NOT EXISTS signup_link (account_id TEXT PRIMARY KEY, epoch INTEGER NOT NULL,"
    " scope TEXT NOT NULL UNIQUE, floor INTEGER NOT NULL, began REAL NOT NULL, sms_enabled INTEGER NOT NULL DEFAULT 1)",
    "CREATE TABLE IF NOT EXISTS signup_processed (scope TEXT NOT NULL, message_id INTEGER NOT NULL,"
    " sent_at REAL NOT NULL, reply TEXT NOT NULL, PRIMARY KEY(scope,message_id))",
    "CREATE TABLE IF NOT EXISTS signup_sms_seen (scope TEXT NOT NULL, project_id TEXT NOT NULL,"
    " revision INTEGER NOT NULL, PRIMARY KEY(scope,project_id))",
    "CREATE TABLE IF NOT EXISTS signup_pairing (account_id TEXT PRIMARY KEY, epoch INTEGER NOT NULL,"
    " digest TEXT NOT NULL, began REAL NOT NULL, expires REAL NOT NULL, completed TEXT)",
    "CREATE TABLE IF NOT EXISTS signup_desktop_choice (slot INTEGER PRIMARY KEY CHECK(slot=1),"
    " path TEXT NOT NULL, account TEXT NOT NULL, scope TEXT NOT NULL)",
)


class WorkspaceUnavailable(ValueError):
    pass


def migrate(db):
    for sql in SCHEMA:
        db.execute(sql)
    columns = {row[1] for row in db.execute("PRAGMA table_info(project)")}
    for name in ("scope", "event_date", "venue"):
        if name not in columns:
            db.execute(f"ALTER TABLE project ADD COLUMN {name} TEXT NOT NULL DEFAULT ''")
    db.execute("CREATE INDEX IF NOT EXISTS signup_project_scope ON project(scope,title)")


def changes(text):
    """Parse a complete edit before committing any part of it."""
    result = {}
    for phrase in re.split(
        r"\s*(?:,\s*(?:and\s+)?|\s+and\s+(?=cap |set |make |switch |move |limit ))", text, flags=re.I
    ):
        if match := CAPACITY.fullmatch(phrase):
            field, value = "capacity", int(match[1])
            if not 1 <= value <= 100000:
                raise ValueError("Choose a capacity between 1 and 100,000.")
        elif match := THEME.fullmatch(phrase):
            field, value = "theme", "dark" if match[1].lower().startswith("dark") else "light"
        elif match := DATE.fullmatch(phrase):
            try:
                value = date.fromisoformat(match[1]).isoformat()
                if value != match[1]:
                    raise ValueError()
            except ValueError:
                raise ValueError(
                    "Which exact date? Use YYYY-MM-DD so the right day appears on the page."
                ) from None
            field = "event_date"
        elif match := VENUE.fullmatch(phrase):
            field, value = "venue", match[1].strip()
            if re.search(
                r"\band\s+(?:invite|email|send|publish|charge|book|buy|delete|cancel)\b", value, re.I
            ):
                raise ValueError("Please send the venue on its own. The draft is unchanged.")
        else:
            raise ValueError("Try “Cap it at 60”, “Set the venue to East Hall”, or “How many signed up?”")
        if field in result:
            raise ValueError(f"Which {field.replace('_', ' ')} should I use? The draft is unchanged.")
        result[field] = value
    return result


def eligible(db, account):
    return db.execute(
        "SELECT epoch FROM accounts WHERE id=? AND enabled=1 AND provisioned=1 "
        "AND sms_provider='bandwidth' AND NOT EXISTS(SELECT 1 FROM company_state "
        "WHERE account_id=accounts.id AND enabled=1)",
        (account,),
    ).fetchone()


def describe_edit(row):
    before, after = json.loads(row["before_json"]), json.loads(row["after_json"])
    diffs = []
    for key in FIELDS:
        if before[key] != after[key]:
            label = "date" if key == "event_date" else key
            diffs.append(f"{label}: {before[key] or 'open'} → {after[key] or 'open'}")
    action = f", undid revision {row['undo_of']}" if row["undo_of"] is not None else ""
    return f"Revision {row['revision']} ({row['source']}{action}) · " + ", ".join(diffs)


class Workspace:
    def __init__(self, path, *, account=None, scope=""):
        self.path, self.account, self.scope = Path(path), account, scope
        if account is None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.connection(write=True) as db:
                migrate(db)

    @classmethod
    def request_pairing(cls, path, account):
        """Return a pending workspace and the one-use command for its linked phone."""
        path = Path(path).resolve(strict=True)
        code = secrets.token_hex(8)
        digest = hashlib.sha256(code.encode("ascii")).hexdigest()
        db = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                row = eligible(db, account)
                if not row:
                    raise WorkspaceUnavailable(
                        "Choose an enabled, provisioned Bandwidth owner in normal mode."
                    )
                migrate(db)
                now = time.time()
                db.execute(
                    "INSERT OR REPLACE INTO signup_pairing VALUES(?,?,?,?,?,NULL)",
                    (account, row[0], digest, now, now + 600),
                )
        finally:
            db.close()
        return (path, account, digest), "Link workspace " + code

    @classmethod
    def claim_pairing(cls, pending):
        path, account, digest = pending
        db = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                owner = eligible(db, account)
                row = db.execute(
                    "SELECT epoch,expires,completed FROM signup_pairing WHERE account_id=? AND digest=?",
                    (account, digest),
                ).fetchone()
                if not owner or not row or row[0] != owner[0] or time.time() >= row[1]:
                    raise WorkspaceUnavailable("The pairing request has expired or was replaced.")
                if row[2] is None:
                    return None
                floor = db.execute(
                    "SELECT coalesce(max(id),0) FROM messages WHERE account_id=?", (account,)
                ).fetchone()[0]
                db.execute(
                    "INSERT OR REPLACE INTO signup_link VALUES(?,?,?,?,?,1)",
                    (account, owner[0], row[2], floor, time.time()),
                )
                db.execute("DELETE FROM signup_pairing WHERE account_id=? AND digest=?", (account, digest))
                return cls(path, account=account, scope=row[2])
        finally:
            db.close()

    def pause_text_access(self):
        with self.connection(write=True) as db:
            db.execute(
                "UPDATE signup_link SET sms_enabled=0 WHERE scope=? AND account_id=?",
                (self.scope, self.account),
            )
            db.execute("DELETE FROM signup_pairing WHERE account_id=?", (self.account,))

    def save_desktop_choice(self, linked):
        with self.connection(write=True) as db:
            db.execute("DELETE FROM signup_desktop_choice")
            if linked is not None:
                db.execute(
                    "INSERT INTO signup_desktop_choice VALUES(1,?,?,?)",
                    (str(linked.path.resolve()), linked.account, linked.scope),
                )

    def saved_desktop_choice(self):
        with self.connection() as db:
            saved = db.execute("SELECT * FROM signup_desktop_choice WHERE slot=1").fetchone()
        if saved is None:
            return self
        linked = Workspace(saved["path"], account=saved["account"], scope=saved["scope"])
        linked.projects()  # Read existing authorization; never re-enable pairing at startup.
        return linked

    @contextmanager
    def connection(self, write=False):
        db = (
            sqlite3.connect(self.path.resolve().as_uri() + "?mode=rw", timeout=5, uri=True)
            if self.account
            else sqlite3.connect(self.path, timeout=5)
        )
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            with db:
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                if self.account is not None:
                    owner = eligible(db, self.account)
                    if (
                        not owner
                        or not db.execute(
                            "SELECT 1 FROM signup_link WHERE account_id=? AND epoch=? AND scope=?",
                            (self.account, owner[0], self.scope),
                        ).fetchone()
                    ):
                        raise WorkspaceUnavailable("This pilot workspace connection is no longer current.")
                yield db
        finally:
            db.close()

    def projects(self):
        with self.connection() as db:
            return db.execute(
                "SELECT id,title FROM project WHERE scope=? ORDER BY rowid DESC", (self.scope,)
            ).fetchall()

    def _get(self, db, project_id):
        return db.execute(
            "SELECT p.*, (SELECT count(*) FROM registration WHERE project_id=p.id) AS filled "
            "FROM project p WHERE id=? AND scope=?",
            (project_id, self.scope),
        ).fetchone()

    def get(self, project_id):
        with self.connection() as db:
            return self._get(db, project_id)

    def guest_list(self, project_id):
        with self.connection() as db:
            if self._get(db, project_id) is None:
                raise WorkspaceUnavailable("Project unavailable.")
            return [
                r[0]
                for r in db.execute(
                    "SELECT name FROM registration WHERE project_id=? ORDER BY rowid", (project_id,)
                )
            ]

    def history(self, project_id):
        with self.connection() as db:
            if self._get(db, project_id) is None:
                return []
            rows = db.execute(
                "SELECT * FROM signup_history WHERE project_id=? ORDER BY revision DESC LIMIT 12",
                (project_id,),
            )
            return [describe_edit(r) for r in rows]

    def register(self, project_id, submission, name):
        name = name.strip()
        if not name or len(name) > 80 or not re.fullmatch(r"[0-9a-f]{32}", submission):
            raise ValueError("Enter a name between 1 and 80 characters.")
        with self.connection(write=True) as db:
            project = self._get(db, project_id)
            if project is None:
                raise ValueError("Project unavailable.")
            if db.execute(
                "SELECT 1 FROM registration WHERE project_id=? AND submission=?", (project_id, submission)
            ).fetchone():
                return "already"
            if project["capacity"] is not None and project["filled"] >= project["capacity"]:
                return "full"
            db.execute("INSERT INTO registration VALUES (?,?,?)", (project_id, submission, name))
            return "registered"

    def command(self, project_id, text, *, expected_revision=None):
        with self.connection(write=True) as db:
            return self.apply(db, project_id, text, expected_revision=expected_revision)

    def apply(self, db, project_id, text, *, expected_revision=None, source="desktop"):
        text = text.strip().rstrip(".!?").strip()
        if create := CREATE.fullmatch(text):
            title = (create[1] or "Event signup").strip()
            project_id = uuid.uuid4().hex
            db.execute("INSERT INTO project (id,title,scope) VALUES (?,?,?)", (project_id, title, self.scope))
            return project_id, f"Created a private signup page for {title}."
        if named := NAMED.fullmatch(text):
            rows = db.execute(
                "SELECT id FROM project WHERE scope=? AND (title=? COLLATE NOCASE OR id=?)",
                (self.scope, named[1], named[1]),
            ).fetchall()
            if len(rows) != 1:
                return (
                    project_id,
                    "I couldn't identify one project by that name. Use the project ID shown on desktop.",
                )
            if project_id is not None and project_id != rows[0][0] and expected_revision is not None:
                return project_id, "Select that project first so you can review its current revision."
            project_id, text = rows[0][0], named[2]
        row = self._get(db, project_id)
        if row is None:
            return project_id, "Try “Make a signup page for Saturday Car Meet”."
        if COUNT.fullmatch(text):
            filled = row["filled"]
            return (
                project_id,
                f"{filled} {'person has' if filled == 1 else 'people have'} signed up for {row['title']}.",
            )
        if text.casefold() in ("show details", "status"):
            return project_id, (
                f"{row['title']} (revision {row['revision']}). {row['event_date'] or 'Date open'}, "
                f"{row['venue'] or 'venue open'}. Registered: {row['filled']}. Capacity: {row['capacity'] or 'open'}."
            )
        if HISTORY.fullmatch(text):
            latest = db.execute(
                "SELECT * FROM signup_history WHERE project_id=? ORDER BY revision DESC LIMIT 1",
                (project_id,),
            ).fetchone()
            return project_id, describe_edit(latest) if latest else "This is the original version."
        if expected_revision is not None and expected_revision != row["revision"]:
            return project_id, STALE_EDIT
        undo_of = None
        if UNDO.fullmatch(text):
            last = db.execute(
                "SELECT h.before_json,h.revision FROM signup_history h WHERE h.project_id=? "
                "AND h.undo_of IS NULL AND NOT EXISTS(SELECT 1 FROM signup_history u "
                "WHERE u.project_id=h.project_id AND u.undo_of=h.revision) ORDER BY h.revision DESC LIMIT 1",
                (project_id,),
            ).fetchone()
            if not last:
                return project_id, "There is no saved edit to undo."
            patch = json.loads(last[0])
            undo_of = last["revision"]
        else:
            try:
                patch = changes(text)
            except ValueError as error:
                return project_id, str(error)
        before = {key: row[key] for key in FIELDS}
        after = before | patch
        if after["capacity"] is not None and after["capacity"] < row["filled"]:
            return (
                project_id,
                f"There are already {row['filled']} registrations. Choose a limit of at least {row['filled']}.",
            )
        if after == before:
            return project_id, "The page already has those settings."
        revision = row["revision"] + 1
        db.execute(
            "INSERT INTO signup_history VALUES (?,?,?,?,?,?)",
            (project_id, revision, json.dumps(before), json.dumps(after), source, undo_of),
        )
        db.execute(
            "UPDATE project SET capacity=?,theme=?,event_date=?,venue=?,revision=? WHERE id=? AND scope=?",
            (*[after[key] for key in FIELDS], revision, project_id, self.scope),
        )
        values = ", ".join(
            f"{k.replace('_', ' ')} {v if v not in (None, '') else 'open'}" for k, v in patch.items()
        )
        return project_id, f"Updated {row['title']} to revision {revision}: {values}."
