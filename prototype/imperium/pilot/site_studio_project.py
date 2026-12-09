"""Local site documents, selected attachments and append-only edit history."""
import csv
import io
import json
import re
import sqlite3
from contextlib import closing
from decimal import Decimal
from pathlib import Path
from uuid import uuid4
from imperium.pilot.site_studio_design import validate_design


def literal(value, limit):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"Expected nonempty text up to {limit} characters.")
    return value.strip()


def validate(doc):
    if not isinstance(doc, dict) or set(doc) - {"design"} != {"title", "intro", "budget", "theme", "sections"}:
        raise ValueError("The model returned an unsupported site structure.")
    if "design" in doc:
        validate_design(doc["design"])
    literal(doc["title"], 100)
    literal(doc["intro"], 600)
    if doc["theme"] not in ("ink", "paper", "forest"):
        raise ValueError("Unknown site theme.")
    if type(doc["budget"]) is not int or not 0 <= doc["budget"] <= 10000000:
        raise ValueError("Enter a whole-dollar budget between 0 and 10 million.")
    sections = doc["sections"]
    if not isinstance(sections, list) or not 1 <= len(sections) <= 5:
        raise ValueError("A site needs one to five sections.")
    for section in sections:
        if not isinstance(section, dict) or set(section) != {"kind", "title", "items"}:
            raise ValueError("Invalid site section.")
        if section["kind"] not in ("guide", "checklist", "faq"):
            raise ValueError("Unsupported section type.")
        literal(section["title"], 120)
        items = section["items"]
        if not isinstance(items, list) or not 1 <= len(items) <= 5:
            raise ValueError("Each section needs one to five items.")
        for item in items:
            if not isinstance(item, dict) or set(item) != {"title", "body"}:
                raise ValueError("Invalid section item.")
            literal(item["title"], 180)
            literal(item["body"], 900)
    return doc


def parse_catalog(path):
    if not path:
        return []
    with Path(path).open("rb") as handle:
        data = handle.read(250001)
    if len(data) > 250000:
        raise ValueError("Catalog limit is 250 KB.")
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    if reader.fieldnames != ["name", "category", "cost", "description"]:
        raise ValueError("Use CSV columns name,category,cost,description in that order.")
    rows = []
    for row in reader:
        if None in row or not re.fullmatch(r"\d{1,7}(\.\d{1,2})?", row["cost"] or ""):
            raise ValueError("Each catalog row needs a nonnegative dollar cost with up to two decimals.")
        rows.append({"name": literal(row["name"], 120), "category": literal(row["category"], 60),
                     "cents": int(Decimal(row["cost"]) * 100), "description": literal(row["description"], 400)})
        if len(rows) > 250:
            raise ValueError("Catalog limit is 250 items.")
    if not rows:
        raise ValueError("The selected catalog contains no items.")
    return rows


class Projects:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY, catalog TEXT NOT NULL, cover BLOB);
                CREATE TABLE IF NOT EXISTS versions(project TEXT NOT NULL REFERENCES projects(id),
                    rev INTEGER NOT NULL, brief TEXT NOT NULL, doc TEXT NOT NULL,
                    PRIMARY KEY(project,rev));
            """)

    def connect(self):
        db = sqlite3.connect(self.path, timeout=8)
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def create(self, doc, brief, rows=(), cover=None):
        validate(doc)
        literal(brief, 3000)
        if cover and (len(cover) > 4000000 or not cover.startswith(b"\xff\xd8\xff")):
            raise ValueError("Choose a JPEG cover smaller than 4 MB.")
        project = uuid4().hex
        with closing(self.connect()) as db, db:
            db.execute("INSERT INTO projects VALUES(?,?,?)", (project, json.dumps(rows), cover))
            db.execute("INSERT INTO versions VALUES(?,?,?,?)", (project, 1, brief, json.dumps(doc)))
        return project

    def list(self):
        with closing(self.connect()) as db:
            return [(p, json.loads(d)["title"]) for p, d in db.execute("""
                SELECT project,doc FROM versions v WHERE rev=(SELECT max(rev)
                FROM versions WHERE project=v.project) ORDER BY v.rowid DESC""")]

    def history(self, project):
        with closing(self.connect()) as db:
            return db.execute("SELECT rev,brief FROM versions WHERE project=? ORDER BY rev DESC",
                              (project,)).fetchall()

    def read(self, project, rev=None):
        with closing(self.connect()) as db:
            row = db.execute("""SELECT rev,doc,catalog,cover FROM versions JOIN projects
                ON projects.id=versions.project WHERE project=? AND (? IS NULL OR rev=?)
                ORDER BY rev DESC LIMIT 1""", (project, rev, rev)).fetchone()
        if not row:
            raise ValueError("Site version could not be found.")
        return row[0], json.loads(row[1]), json.loads(row[2]), row[3]

    def change(self, project, base, brief, patch=None, restore=None):
        literal(brief, 3000)
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT rev,doc FROM versions WHERE project=? ORDER BY rev DESC LIMIT 1",
                             (project,)).fetchone()
            if not row or row[0] != base:
                raise ValueError("A newer edit exists. Reopen the latest version before editing.")
            current = json.loads(row[1])
            if restore is not None:
                source = db.execute("SELECT doc FROM versions WHERE project=? AND rev=?",
                                    (project, restore)).fetchone()
                if not source:
                    raise ValueError("Version could not be found.")
                updated = json.loads(source[0])
            else:
                if not isinstance(patch, dict):
                    raise ValueError("The requested edit was incomplete.")
                updated = validate({**current, **patch})
            if updated == current:
                raise ValueError("The design is already at that version or the edit changed nothing.")
            db.execute("INSERT INTO versions VALUES(?,?,?,?)",
                       (project, base + 1, brief, json.dumps(updated)))
            return base + 1
