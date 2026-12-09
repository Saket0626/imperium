"""Local signup project storage and text controls for the desktop alpha."""
from contextlib import contextmanager
from pathlib import Path
import re
import sqlite3
import uuid


class Workspace:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS project (
                    id TEXT PRIMARY KEY, title TEXT NOT NULL, capacity INTEGER,
                    theme TEXT NOT NULL DEFAULT 'light', revision INTEGER NOT NULL DEFAULT 1
                );
                CREATE TABLE IF NOT EXISTS registration (
                    project_id TEXT NOT NULL REFERENCES project(id),
                    submission TEXT NOT NULL, name TEXT NOT NULL,
                    PRIMARY KEY (project_id, submission)
                );
            """)

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            with db:
                yield db
        finally:
            db.close()

    def projects(self):
        with self.connection() as db:
            return db.execute("SELECT id,title FROM project ORDER BY rowid DESC").fetchall()

    def get(self, project_id):
        with self.connection() as db:
            return db.execute(
                "SELECT project.*, (SELECT count(*) FROM registration WHERE project_id=project.id) AS filled "
                "FROM project WHERE id=?", (project_id,)
            ).fetchone()

    def register(self, project_id, submission, name):
        name = name.strip()
        if not name or len(name) > 80 or not re.fullmatch(r"[0-9a-f]{32}", submission):
            raise ValueError("Enter a name between 1 and 80 characters.")
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            project = db.execute("SELECT capacity FROM project WHERE id=?", (project_id,)).fetchone()
            if project is None:
                raise ValueError("Project unavailable.")
            if db.execute("SELECT 1 FROM registration WHERE project_id=? AND submission=?",
                          (project_id, submission)).fetchone():
                return "already"
            filled = db.execute("SELECT count(*) FROM registration WHERE project_id=?", (project_id,)).fetchone()[0]
            if project["capacity"] is not None and filled >= project["capacity"]:
                return "full"
            db.execute("INSERT INTO registration VALUES (?,?,?)", (project_id, submission, name))
            return "registered"

    def command(self, project_id, text):
        text = text.strip().rstrip(".!?").strip()
        create = re.fullmatch(r"(?:please\s+)?(?:build|create|make|start)\s+(?:me\s+)?(?:a\s+)?"
                              r"(?:sign[ -]?up|registration|rsvp)\s+(?:page|site|website)"
                              r"(?:\s+(?:for|called|named)\s+(.{1,100}))?", text, re.I)
        if create:
            title = (create[1] or "Event signup").strip()
            project_id = uuid.uuid4().hex
            with self.connection() as db:
                db.execute("INSERT INTO project (id,title) VALUES (?,?)", (project_id, title))
            return project_id, f'Created a private signup page for {title}.'
        project = self.get(project_id)
        if project is None:
            return project_id, 'Try “Make a signup page for Saturday Car Meet”.'
        capacity = re.fullmatch(r"(?:cap (?:it|this|signups|registrations) at|"
                                r"set (?:the )?(?:capacity|limit) to|limit (?:it|signups) to)\s+"
                                r"(\d{1,6})(?:\s+(?:people|cars|places|spots))?", text, re.I)
        theme = re.fullmatch(r"(?:make (?:it|the page) |switch to )(dark(?:er)?|light(?:er)?)(?: mode)?", text, re.I)
        if capacity or theme:
            with self.connection() as db:
                db.execute("BEGIN IMMEDIATE")
                if capacity:
                    value = int(capacity[1])
                    if not 1 <= value <= 100000:
                        return project_id, "Choose a capacity between 1 and 100,000."
                    filled = db.execute("SELECT count(*) FROM registration WHERE project_id=?", (project_id,)).fetchone()[0]
                    if value < filled:
                        return project_id, f"There are already {filled} registrations. Choose a limit of at least {filled}."
                    db.execute("UPDATE project SET capacity=?, revision=revision+1 WHERE id=? AND capacity IS NOT ?",
                               (value, project_id, value))
                    return project_id, f"The page now accepts up to {value} registrations."
                value = "dark" if theme[1].lower().startswith("dark") else "light"
                db.execute("UPDATE project SET theme=?, revision=revision+1 WHERE id=? AND theme<>?",
                           (value, project_id, value))
                return project_id, f"The page now uses the {value} theme."
        if re.fullmatch(r"(?:how many (?:people |cars )?(?:signed up|registered)|(?:show|get) (?:the )?signup count)", text, re.I):
            filled = project["filled"]
            return project_id, f"{filled} {'person has' if filled == 1 else 'people have'} signed up for {project['title']}."
        return project_id, 'Try “Cap it at 60”, “Make it darker”, or “How many signed up?”'
