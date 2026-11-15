"""Local broker: fixture actions/memory plus explicitly supplied selected text.
Advisory coordination and UI consent assertions are not a security sandbox.
"""
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, time as day_time, timedelta
import fcntl
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import time
import uuid
from zoneinfo import ZoneInfo


class Busy(RuntimeError):
    pass


class Rejected(ValueError):
    pass


GOAL_LIMIT = 50
GOAL_MILESTONE_LIMIT = 12
GOAL_STORAGE_BYTES = 65536
GOAL_STATES = {"active", "paused", "completed", "cancelled"}
GOAL_TRANSITIONS = {
    "active": {"paused", "completed", "cancelled"},
    "paused": {"active", "cancelled"},
}


def _goal_text_valid(text):
    try:
        return (type(text) is str and bool(text.strip()) and text.isprintable()
                and len(text.encode("utf-8")) <= 512)
    except UnicodeError:
        return False


def _goal_date_valid(value):
    if value == "":
        return True
    if type(value) is not str or len(value) != 10:
        return False
    try:
        return date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def _validate_goal_milestones(items):
    if type(items) is not list or len(items) > GOAL_MILESTONE_LIMIT:
        raise ValueError()
    seen = set()
    for item in items:
        if (type(item) is not dict or set(item) != {"id", "title", "done"}
                or str(uuid.UUID(item["id"])) != item["id"] or item["id"] in seen
                or not _goal_text_valid(item["title"]) or type(item["done"]) is not bool):
            raise ValueError()
        seen.add(item["id"])


def _update_goal_milestone(goal, update):
    items = goal.setdefault("milestones", [])
    title = update.get("milestone_title")
    if title is not None:
        if not _goal_text_valid(title):
            raise Rejected("tracked-goal-milestone-title")
    if "milestone_id" not in update:
        if len(items) >= GOAL_MILESTONE_LIMIT:
            raise Rejected("tracked-goal-milestone-limit")
        items.append(dict(id=str(uuid.uuid4()), title=title, done=False))
        return
    item = next((entry for entry in items if entry["id"] == update["milestone_id"]), None)
    if item is None:
        raise Rejected("tracked-goal-stale")
    if title is not None:
        item["title"] = title
    elif "done" in update:
        item["done"] = update["done"]
    else:
        items.remove(item)


def _validate_goal_dependencies(goals):
    by_id = {goal["id"]: goal for goal in goals}
    visiting = set()
    visited = set()

    def visit(goal_id):
        if goal_id in visiting or goal_id not in by_id:
            raise ValueError()
        if goal_id in visited:
            return
        visiting.add(goal_id)
        goal = by_id[goal_id]
        dependencies = goal.get("dependencies", [])
        if (type(dependencies) is not list or len(dependencies) >= GOAL_LIMIT
                or any(type(item) is not str for item in dependencies)
                or len(set(dependencies)) != len(dependencies)):
            raise ValueError()
        for dependency in dependencies:
            visit(dependency)
            if goal["state"] == "completed" and by_id[dependency]["state"] != "completed":
                raise ValueError()
        visiting.remove(goal_id)
        visited.add(goal_id)

    for goal_id in by_id:
        visit(goal_id)


def parse_tracked_goals(raw):
    """Read bounded, profile-owned user-entered goal records."""
    try:
        if len(raw.encode("utf-8")) > GOAL_STORAGE_BYTES:
            raise ValueError()
        rows = json.loads(raw)
        if type(rows) is not list or len(rows) > GOAL_LIMIT:
            raise ValueError()
        seen = set()
        for row in rows:
            required = {"id", "title", "state", "revision"}
            if (type(row) is not dict or not required <= row.keys() <= required | {"criteria", "target_date", "milestones", "dependencies"}
                    or ("criteria" in row and row["criteria"] != "" and not _goal_text_valid(row["criteria"]))
                    or not _goal_date_valid(row.get("target_date", ""))
                    or str(uuid.UUID(row["id"])) != row["id"] or row["id"] in seen
                    or not _goal_text_valid(row["title"]) or row["state"] not in GOAL_STATES
                    or type(row["revision"]) is not int or not 1 <= row["revision"] <= 2147483647):
                raise ValueError()
            _validate_goal_milestones(row.get("milestones", []))
            seen.add(row["id"])
        _validate_goal_dependencies(rows)
        return rows
    except (ValueError, TypeError, AttributeError, RecursionError):
        raise Rejected("tracked-goals-unavailable") from None


CALENDAR_RETENTION_SECONDS = 86400
CALENDAR_RETAINED_REVIEW_KEY = 'calendar_retained_review'
_CALENDAR_FINGERPRINT = re.compile(r'[a-f0-9]{64}')
_RETAINED_CALENDAR_BOUND = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:Z|[+]00:00)')


def parse_retained_calendar_reviews(raw):
    """Validate the stored record without establishing current consent."""
    def unique(pairs):
        value = {}
        for key, item in pairs:
            if key in value:
                raise ValueError('duplicate calendar review field')
            value[key] = item
        return value

    if type(raw) is not str or len(raw) > 16000 or not raw.isascii():
        raise ValueError('calendar review storage size')
    value = json.loads(raw, object_pairs_hook=unique)
    if type(value) is not dict or not value.keys() <= {'calendar', 'workspace'}:
        raise ValueError('calendar review source')
    for entry in value.values():
        if (type(entry) is not dict or set(entry) != {'epoch','binding','created','expires','start','end','occurrences'}
                or type(entry['epoch']) is not str or str(uuid.UUID(entry['epoch'])) != entry['epoch']
                or type(entry['binding']) is not str or not _CALENDAR_FINGERPRINT.fullmatch(entry['binding'])
                or type(entry['created']) is not int or type(entry['expires']) is not int
                or not 0 <= entry['created'] < entry['expires'] < 2**53
                or entry['expires'] - entry['created'] != CALENDAR_RETENTION_SECONDS):
            raise ValueError('calendar review record')
        if any(type(entry[key]) is not str or not _RETAINED_CALENDAR_BOUND.fullmatch(entry[key])
               for key in ('start','end')):
            raise ValueError('calendar review window')
        start, end = (datetime.fromisoformat(entry[key].replace('Z','+00:00')) for key in ('start','end'))
        if not timedelta() < end - start <= timedelta(days=7):
            raise ValueError('calendar review window')
        rows = entry['occurrences']
        if (type(rows) is not dict or len(rows) > 50 or any(
                not _CALENDAR_FINGERPRINT.fullmatch(key) or type(item) is not str or
                not _CALENDAR_FINGERPRINT.fullmatch(item) for key, item in rows.items())):
            raise ValueError('calendar review occurrence')
    return value


@dataclass(frozen=True)
class SourceSnapshot:
    source_id: str
    content: bytes
    revision: str
    sha256: str
    grant_id: str
    generation: int
    store_epoch: str


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


@contextmanager
def database(path, *, timeout=1):
    db = sqlite3.connect(path, timeout=timeout)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA synchronous=FULL")
        with db:
            yield db
    finally:
        db.close()


class Broker:
    def __init__(self, root, clock=time.time, *, prune_calendar_retention=False):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.clock = clock
        self.task_path = self.root / "tasks.sqlite3"
        self.provider_path = self.root / "simulated-provider.sqlite3"
        with self.ownership():
            with database(self.task_path) as db:
                db.executescript("""
                    CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
                    CREATE TABLE IF NOT EXISTS grants(id TEXT PRIMARY KEY, generation INTEGER NOT NULL,
                        active INTEGER NOT NULL, capability TEXT NOT NULL);
                    CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY, intent TEXT NOT NULL,
                        intent_hash TEXT NOT NULL, grant_id TEXT NOT NULL, generation INTEGER,
                        expires REAL NOT NULL, desired TEXT NOT NULL, outcome TEXT NOT NULL,
                        issued INTEGER NOT NULL DEFAULT 0, receipt TEXT, provider_epoch TEXT NOT NULL);
                    CREATE TABLE IF NOT EXISTS memory(id TEXT PRIMARY KEY, value TEXT NOT NULL,
                        grant_id TEXT NOT NULL, generation INTEGER NOT NULL, forgotten INTEGER NOT NULL DEFAULT 0);
                    CREATE TABLE IF NOT EXISTS sources(id TEXT PRIMARY KEY, content BLOB NOT NULL,
                        revision TEXT NOT NULL, sha256 TEXT NOT NULL, grant_id TEXT NOT NULL,
                        generation INTEGER NOT NULL);
                    CREATE TABLE IF NOT EXISTS source_acquisitions(source_id TEXT PRIMARY KEY
                        REFERENCES sources(id) ON DELETE CASCADE, metadata TEXT NOT NULL);
                    CREATE TABLE IF NOT EXISTS canvas_api_permits(grant_id TEXT PRIMARY KEY
                        REFERENCES grants(id), origin TEXT NOT NULL, account_id TEXT NOT NULL,
                        requests TEXT NOT NULL, expires INTEGER NOT NULL, store_epoch TEXT NOT NULL);
                """)
                db.execute("INSERT OR IGNORE INTO meta VALUES('epoch',?)", (str(uuid.uuid4()),))
                db.execute("INSERT OR IGNORE INTO meta VALUES('recovery_required','0')")
                if prune_calendar_retention:
                    self._prune_expired_calendar_reviews(db)
            with database(self.provider_path) as db:
                db.executescript("""
                    CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
                    CREATE TABLE IF NOT EXISTS effects(operation TEXT PRIMARY KEY, intent_hash TEXT NOT NULL,
                        receipt TEXT NOT NULL);
                """)
                db.execute("INSERT OR IGNORE INTO meta VALUES('epoch',?)", (str(uuid.uuid4()),))

    @contextmanager
    def ownership(self):
        # Keep this inode stable. All cooperating commands must use this lock.
        with (self.root / "broker.lock").open("a+b") as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise Busy("broker busy; no change applied") from error
            try:
                yield
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)

    def _provider_epoch(self):
        with database(self.provider_path) as db:
            return db.execute("SELECT value FROM meta WHERE key='epoch'").fetchone()[0]

    @staticmethod
    def _store_current(db):
        return db.execute("SELECT value FROM meta WHERE key='recovery_required'").fetchone()[0] == "0"

    @classmethod
    def _require_current(cls, db):
        if not cls._store_current(db):
            raise Rejected("restore-unconfirmed")

    def _calendar_retention_records(self, db, row):
        epoch = db.execute("SELECT value FROM meta WHERE key='epoch'").fetchone()[0]
        rows = parse_retained_calendar_reviews(row[0]) if row else {}
        now = int(self.clock())
        if any(entry['epoch'] != epoch or entry['created'] > now for entry in rows.values()):
            raise ValueError('calendar review ownership or clock')
        current = {key: entry for key, entry in rows.items() if now < entry['expires']}
        return rows, current, epoch, now

    @staticmethod
    def _write_calendar_retention_records(db, records):
        if records:
            raw = json.dumps(records, separators=(',', ':'), sort_keys=True)
            parse_retained_calendar_reviews(raw)
            db.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (CALENDAR_RETAINED_REVIEW_KEY, raw))
        else:
            db.execute("DELETE FROM meta WHERE key=?", (CALENDAR_RETAINED_REVIEW_KEY,))

    def _prune_expired_calendar_reviews(self, db):
        if not self._store_current(db):
            return
        row = db.execute("SELECT value FROM meta WHERE key=?", (CALENDAR_RETAINED_REVIEW_KEY,)).fetchone()
        if row is None:
            return
        try:
            records, current, _, _ = self._calendar_retention_records(db, row)
        except (TypeError, ValueError, OverflowError, RecursionError):
            return
        if records != current:
            self._write_calendar_retention_records(db, current)

    def prune_expired_calendar_reviews(self):
        with self.ownership(), database(self.task_path, timeout=0) as db:
            self._prune_expired_calendar_reviews(db)

    def chat_appearance(self):
        with database(self.task_path) as db:
            if not self._store_current(db):
                return "dark"
            row = db.execute("SELECT value FROM meta WHERE key='chat_appearance'").fetchone()
            return "light" if row and row["value"] == "light" else "dark"

    def set_chat_appearance(self, theme):
        if theme not in ("dark", "light"):
            raise Rejected("invalid chat appearance")
        with self.ownership(), database(self.task_path) as db:
            self._require_current(db)
            db.execute("INSERT OR REPLACE INTO meta VALUES('chat_appearance', ?)", (theme,))
        return {"status": "saved", "theme": theme}

    def tracked_goals(self, *, title=None, criteria="", target_date="", update=None):
        if title is not None and not _goal_text_valid(title):
            raise Rejected("tracked-goal-title")
        if update is not None and "criteria" in update:
            criteria = update["criteria"]
        if criteria != "" and not _goal_text_valid(criteria):
            raise Rejected("tracked-goal-criteria")
        if update is not None and "target_date" in update:
            target_date = update["target_date"]
        if not _goal_date_valid(target_date):
            raise Rejected("tracked-goal-target-date")
        try:
            with self.ownership(), database(self.task_path) as db:
                self._require_current(db)
                epoch = db.execute("SELECT value FROM meta WHERE key='epoch'").fetchone()[0]
                row = db.execute("SELECT value FROM meta WHERE key='tracked_goals'").fetchone()
                goals = parse_tracked_goals(row["value"]) if row else []
                if title is not None:
                    if len(goals) >= GOAL_LIMIT:
                        raise Rejected("tracked-goal-limit")
                    goals.append(dict(id=str(uuid.uuid4()), title=title, criteria=criteria,
                                      target_date=target_date, state="active", revision=1))
                if update is not None:
                    goal = next((item for item in goals if item["id"] == update["id"]), None)
                    if (update["epoch"] != epoch or goal is None
                            or update["revision"] != goal["revision"]):
                        raise Rejected("tracked-goal-stale")
                    allowed = GOAL_TRANSITIONS.get(goal["state"], ())
                    if (goal["revision"] == 2147483647 or not allowed
                            or ("state" in update and update["state"] not in allowed)):
                        raise Rejected("tracked-goal-transition")
                    if "criteria" in update:
                        goal["criteria"] = criteria
                    if "target_date" in update:
                        goal["target_date"] = target_date
                    if "state" in update:
                        if update["state"] == "completed" and any(
                                entry["id"] in goal.get("dependencies", []) and entry["state"] != "completed"
                                for entry in goals):
                            raise Rejected("tracked-goal-prerequisites-incomplete")
                        goal["state"] = update["state"]
                    if "dependency_id" in update:
                        dependencies = goal.setdefault("dependencies", [])
                        dependency = update["dependency_id"]
                        if update["linked"] == (dependency in dependencies):
                            raise Rejected("tracked-goal-dependency-unchanged")
                        if update["linked"]:
                            dependencies.append(dependency)
                        else:
                            dependencies.remove(dependency)
                        try:
                            _validate_goal_dependencies(goals)
                        except ValueError:
                            raise Rejected("tracked-goal-dependency-invalid") from None
                    if "milestone_title" in update or "milestone_id" in update:
                        _update_goal_milestone(goal, update)
                    goal["revision"] += 1
                if title is not None or update is not None:
                    raw = json.dumps(goals, ensure_ascii=False, separators=(",", ":"))
                    if len(raw.encode("utf-8")) > GOAL_STORAGE_BYTES:
                        raise Rejected("tracked-goal-storage-limit")
                    db.execute("INSERT OR REPLACE INTO meta VALUES('tracked_goals', ?)", (raw,))
            return {"status": "tracked-goals", "epoch": epoch, "goals": goals}
        except sqlite3.Error:
            raise Rejected("tracked-goals-unavailable") from None

    @staticmethod
    def _receipt(raw, task):
        try:
            receipt = json.loads(raw)
            if not isinstance(receipt, dict) or set(receipt) != {
                    "operation", "intent_hash", "provider_epoch", "adapter", "receipt_id"}:
                return None
            if (receipt["operation"] != task["id"] or receipt["intent_hash"] != task["intent_hash"]
                    or receipt["provider_epoch"] != task["provider_epoch"] or receipt["adapter"] != "simulated"):
                return None
            uuid.UUID(receipt["receipt_id"])
            return receipt
        except (TypeError, ValueError, AttributeError):
            return None

    def grant(self, grant_id, capability, reuse_active=False):
        if type(reuse_active) is not bool or (reuse_active and capability != "profile-fixture"):
            raise Rejected("unsupported grant reuse")
        if capability not in {"booking-fixture", "memory-fixture", "source-fixture", "profile-fixture"}:
            raise Rejected("unsupported fixture capability")
        if not isinstance(grant_id, str) or not 1 <= len(grant_id) <= 80:
            raise Rejected("invalid grant id")
        with self.ownership(), database(self.task_path) as db:
            self._require_current(db)
            old = db.execute("SELECT * FROM grants WHERE id=?", (grant_id,)).fetchone()
            if reuse_active and old and old["active"] and old["capability"] == capability:
                return {"id": grant_id, "generation": old["generation"], "active": True, "capability": capability}
            generation = old["generation"] + 1 if old else 1
            db.execute("INSERT OR REPLACE INTO grants VALUES(?,?,1,?)", (grant_id, generation, capability))
        return {"id": grant_id, "generation": generation, "active": True, "capability": capability}

    def revoke(self, grant_id):
        with self.ownership(), database(self.task_path) as db:
            row = db.execute("SELECT * FROM grants WHERE id=?", (grant_id,)).fetchone()
            if not row:
                raise Rejected("unknown grant")
            db.execute("UPDATE grants SET generation=generation+1,active=0 WHERE id=?", (grant_id,))
            db.execute("UPDATE tasks SET desired='revoked' WHERE grant_id=?", (grant_id,))
        return {"id": grant_id, "state": "applied", "generation": row["generation"] + 1}

    @staticmethod
    def _intent(intent):
        fields = {"venue", "date", "time", "timezone", "party_size"}
        if not isinstance(intent, dict) or set(intent) != fields:
            raise Rejected("exact venue/date/time/timezone/party_size required")
        if not isinstance(intent["venue"], str) or not intent["venue"].strip() or len(intent["venue"]) > 120:
            raise Rejected("invalid venue")
        if type(intent["party_size"]) is not int or not 1 <= intent["party_size"] <= 20:
            raise Rejected("invalid party size")
        for field, limit in (("date", 10), ("time", 5), ("timezone", 64)):
            if not isinstance(intent[field], str) or not 1 <= len(intent[field]) <= limit:
                raise Rejected("bounded local date/time/zone required")
        try:
            parsed_date = date.fromisoformat(intent["date"])
            parsed = day_time.fromisoformat(intent["time"])
            if parsed_date.isoformat() != intent["date"] or parsed.strftime("%H:%M") != intent["time"]:
                raise ValueError("date and time must be YYYY-MM-DD / HH:MM")
            ZoneInfo(intent["timezone"])
        except (ValueError, TypeError, KeyError) as error:
            raise Rejected("invalid local date/time/zone") from error
        return dict(intent)

    def prepare(self, intent, grant_id, expires):
        intent = self._intent(intent)
        if type(expires) not in (float, int) or not self.clock() < expires < float("inf"):
            raise Rejected("expiry must be a finite future instant")
        operation = str(uuid.uuid4())
        with self.ownership():
            epoch = self._provider_epoch()
            with database(self.task_path) as db:
                db.execute("INSERT INTO tasks VALUES(?,?,?,?,NULL,?,'running','prepared',0,NULL,?)",
                           (operation, json.dumps(intent, sort_keys=True), digest(intent), grant_id, expires, epoch))
        return self.show(operation)

    @staticmethod
    def _task(db, operation):
        task = db.execute("SELECT * FROM tasks WHERE id=?", (operation,)).fetchone()
        if not task:
            raise Rejected("unknown task")
        return task

    def _check(self, db, task, admitted=True):
        grant = db.execute("SELECT * FROM grants WHERE id=?", (task["grant_id"],)).fetchone()
        if db.execute("SELECT value FROM meta WHERE key='recovery_required'").fetchone()[0] != "0":
            return "restore-unconfirmed"
        if task["desired"] != "running":
            return task["desired"]
        if self.clock() >= task["expires"]:
            return "expired"
        if not grant or not grant["active"] or grant["capability"] != "booking-fixture":
            return "grant-denied"
        if admitted and grant["generation"] != task["generation"]:
            return "stale-generation"
        if digest(json.loads(task["intent"])) != task["intent_hash"]:
            return "intent-mismatch"
        return None

    def admit(self, operation):
        with self.ownership(), database(self.task_path) as db:
            task = self._task(db, operation)
            if task["issued"] or task["outcome"] != "prepared":
                raise Rejected("only a fresh prepared task can be admitted")
            reason = self._check(db, task, admitted=False)
            if reason:
                raise Rejected(reason)
            generation = db.execute("SELECT generation FROM grants WHERE id=?", (task["grant_id"],)).fetchone()[0]
            db.execute("UPDATE tasks SET generation=?,outcome='admitted' WHERE id=?", (generation, operation))
        return self.show(operation)

    def issue(self, operation, *, _fault=lambda phase: None):
        # The lock intentionally spans independent commits and the short fixture effect.
        with self.ownership():
            current_epoch = self._provider_epoch()
            with database(self.task_path) as db:
                task = self._task(db, operation)
                if task["issued"]:
                    raise Rejected("already issued; reconcile, never replay")
                if task["outcome"] != "admitted":
                    raise Rejected("task not admitted")
                reason = self._check(db, task)
                if task["provider_epoch"] != current_epoch:
                    reason = "provider-epoch-unconfirmed"
                if reason:
                    db.execute("UPDATE tasks SET outcome=? WHERE id=?", ("pre-issue-rejected:" + reason, operation))
                else:
                    db.execute("UPDATE tasks SET issued=1,outcome='unknown-commit' WHERE id=?", (operation,))
            if not reason:
                _fault("after-issued")
                with database(self.task_path) as db:
                    reason = self._check(db, self._task(db, operation))
                    if reason:
                        db.execute("UPDATE tasks SET outcome=? WHERE id=?", ("not-dispatched:" + reason, operation))
                if not reason:
                    receipt = {"operation": operation, "intent_hash": task["intent_hash"],
                               "provider_epoch": current_epoch, "adapter": "simulated", "receipt_id": str(uuid.uuid4())}
                    with database(self.provider_path) as provider:
                        provider.execute("INSERT INTO effects VALUES(?,?,?)", (operation, task["intent_hash"], json.dumps(receipt)))
                    _fault("after-provider-commit")
                    with database(self.task_path) as db:
                        db.execute("UPDATE tasks SET outcome='committed-witness',receipt=? WHERE id=?", (json.dumps(receipt), operation))
        return self.show(operation)

    def reconcile(self, operation):
        with self.ownership():
            with database(self.task_path) as db:
                task = self._task(db, operation)
                current_store = self._store_current(db)
                if not task["issued"]:
                    raise Rejected("unissued task has no uncertain dispatch")
            with database(self.provider_path) as provider:
                epoch = provider.execute("SELECT value FROM meta WHERE key='epoch'").fetchone()[0]
                witness = provider.execute("SELECT * FROM effects WHERE operation=?", (operation,)).fetchone()
            # Fixture ledger is synthetic/local. A real connector needs current read authority.
            valid = (current_store and witness and epoch == task["provider_epoch"]
                     and witness["intent_hash"] == task["intent_hash"] and self._receipt(witness["receipt"], task))
            with database(self.task_path) as db:
                if valid:
                    db.execute("UPDATE tasks SET outcome='committed-witness',receipt=? WHERE id=?", (witness["receipt"], operation))
                elif task["outcome"] == "committed-witness":
                    # Retain the historical receipt; it is no longer a current provider confirmation.
                    db.execute("UPDATE tasks SET outcome='unknown-current-provider' WHERE id=?", (operation,))
        return self.show(operation)

    def show(self, operation):
        with self.ownership(), database(self.task_path) as db:
            task = dict(self._task(db, operation))
            current_epoch = self._provider_epoch()
            current_store = self._store_current(db)
        task["intent"] = json.loads(task["intent"])
        task["receipt"] = self._receipt(task["receipt"], task) if task["receipt"] else None
        task["evidence_freshness"] = "same-epoch" if current_store and current_epoch == task["provider_epoch"] else "epoch-unconfirmed"
        task["receipt_scope"] = "historical-fixture-witness" if task["receipt"] else "none"
        if task["outcome"] == "committed-witness" and (not task["receipt"] or task["evidence_freshness"] != "same-epoch"):
            task["outcome"] = "unknown-current-provider"
        task["adapter"] = "simulated"
        return task

    def remember(self, key, value, grant_id):
        if not isinstance(key, str) or not 1 <= len(key) <= 80:
            raise Rejected("bounded memory identity required")
        if not isinstance(value, str) or len(value.encode()) > 4096:
            raise Rejected("bounded synthetic memory text required")
        with self.ownership(), database(self.task_path) as db:
            self._require_current(db)
            grant = db.execute("SELECT * FROM grants WHERE id=?", (grant_id,)).fetchone()
            if not grant or not grant["active"] or grant["capability"] != "memory-fixture":
                raise Rejected("memory grant denied")
            db.execute("INSERT OR REPLACE INTO memory VALUES(?,?,?,?,0)", (key, value, grant_id, grant["generation"]))

    def forget(self, key):
        with self.ownership(), database(self.task_path) as db:
            db.execute("UPDATE memory SET forgotten=1 WHERE id=?", (key,))
        return {"id": key, "retrieval": "excluded", "purge": "not-run"}

    def recall(self):
        with self.ownership(), database(self.task_path) as db:
            if not self._store_current(db):
                return []
            return [dict(row) for row in db.execute("""SELECT memory.id,memory.value FROM memory JOIN grants
                ON memory.grant_id=grants.id WHERE memory.forgotten=0 AND grants.active=1
                AND grants.capability='memory-fixture' AND memory.generation=grants.generation ORDER BY memory.id""")]

    def register_source(self, source_id, content, revision, grant_id):
        if not isinstance(content, bytes) or len(content) > 65536:
            raise Rejected("bounded synthetic source bytes required")
        if not all(isinstance(x, str) and 1 <= len(x) <= 120 for x in (source_id, revision)):
            raise Rejected("source identity and revision required")
        with self.ownership(), database(self.task_path) as db:
            self._require_current(db)
            grant = db.execute("SELECT * FROM grants WHERE id=?", (grant_id,)).fetchone()
            if not grant or not grant["active"] or grant["capability"] != "source-fixture":
                raise Rejected("source grant denied")
            db.execute("INSERT OR REPLACE INTO sources VALUES(?,?,?,?,?,?)", (source_id, content, revision,
                       hashlib.sha256(content).hexdigest(), grant_id, grant["generation"]))
            db.execute("DELETE FROM source_acquisitions WHERE source_id=?", (source_id,))

    def import_fixture(self, directory, name, source_id, revision, grant_id):
        """Explicit one-file synthetic import; no scanning or private connector.

        The chosen directory's ancestors are trusted fixture configuration.
        Ownership covers the bounded read, so a competing revoke is busy until
        its own commit. Byte bounds are not an I/O deadline or OS containment.
        """
        from dataclasses import asdict
        from .selected_file import read_fixture, FixtureReadError
        for value, bound in ((name, 120), (source_id, 120), (revision, 120), (grant_id, 80)):
            try:
                valid = isinstance(value, str) and 1 <= len(value.encode("utf-8")) <= bound
            except UnicodeEncodeError:
                valid = False
            if not valid:
                raise Rejected("bounded fixture identity required")
        with self.ownership(), database(self.task_path) as db:
            self._require_current(db)
            grant = db.execute("SELECT * FROM grants WHERE id=?", (grant_id,)).fetchone()
            if not grant or not grant["active"] or grant["capability"] != "source-fixture":
                raise Rejected("source grant denied")
            generation = grant["generation"]
            try:
                snapshot = read_fixture(directory, name)
            except FixtureReadError as error:
                raise Rejected("fixture-read:" + error.reason) from None
            self._require_current(db)
            fresh = db.execute("SELECT * FROM grants WHERE id=?", (grant_id,)).fetchone()
            if (not fresh or not fresh["active"] or fresh["capability"] != "source-fixture"
                    or fresh["generation"] != generation):
                raise Rejected("source grant changed during read")
            # Recompute at the broker boundary; a reader's digest is metadata,
            # never an independent permission or coherent-version certificate.
            digest = hashlib.sha256(snapshot.content).hexdigest()
            if digest != snapshot.sha256:
                raise Rejected("fixture-read:digest-mismatch")
            receipt = {"kind": "synthetic-selected-text", "source_id": source_id,
                       "selected_name": name, "revision": revision, "revision_origin": "caller-label",
                       "sha256": digest, "grant_id": grant_id, "generation": generation,
                       "file_identity": asdict(snapshot.file_identity), "coherence": snapshot.coherence}
            db.execute("INSERT OR REPLACE INTO sources VALUES(?,?,?,?,?,?)",
                       (source_id, snapshot.content, revision, digest, grant_id, generation))
            db.execute("INSERT OR REPLACE INTO source_acquisitions VALUES(?,?)",
                       (source_id, json.dumps(receipt, ensure_ascii=False)))
        return receipt

    def plan(self, source_id):
        from .planner import plan_fixture
        with self.ownership(), database(self.task_path) as db:
            self._require_current(db)
            source = db.execute("SELECT * FROM sources WHERE id=?", (source_id,)).fetchone()
            if not source:
                raise Rejected("unknown source")
            grant = db.execute("SELECT * FROM grants WHERE id=?", (source["grant_id"],)).fetchone()
            if not grant or not grant["active"] or grant["capability"] != "source-fixture" or grant["generation"] != source["generation"]:
                raise Rejected("source grant denied or stale")
            result = plan_fixture(source["content"], source_id=source_id, revision=source["revision"],
                                  expected_sha256=source["sha256"], start=0, end=len(source["content"]))
            result["grant_generation"] = source["generation"]
            result["adapter"] = "closed-synthetic-template"
            acquisition = db.execute("SELECT metadata FROM source_acquisitions WHERE source_id=?", (source_id,)).fetchone()
            if acquisition:
                result["source_acquisition"] = json.loads(acquisition[0])
            return result

    def effects(self):
        with self.ownership(), database(self.provider_path) as db:
            return [dict(row) for row in db.execute("SELECT * FROM effects ORDER BY operation")]

    def source_snapshot(self, source_id):
        """Read one current granted source, never scan or return denied bytes."""
        with self.ownership(), database(self.task_path) as db:
            return self._source_snapshot(db, source_id)

    def _source_snapshot(self, db, source_id):
        """Caller holds broker ownership; never acquire that lock recursively."""
        if type(source_id) is not str or not 1 <= len(source_id) <= 120:
            raise Rejected("source identity required")
        self._require_current(db)
        source = db.execute("SELECT * FROM sources WHERE id=?", (source_id,)).fetchone()
        if source is None:
            raise Rejected("unknown source")
        grant = db.execute("SELECT * FROM grants WHERE id=?", (source["grant_id"],)).fetchone()
        if (not grant or not grant["active"] or grant["capability"] not in {"source-fixture", "selected-text", "selected-calendar", "selected-gmail-message", "selected-canvas-assignment", "selected-canvas-courses", "selected-canvas-roster", "canvas-api-source"}
                or grant["generation"] != source["generation"]):
            raise Rejected("source grant denied or stale")
        if grant['capability'] == 'canvas-api-source':
            from .canvas_account_sources import validate_api_source
            validate_api_source(db, source)
        content = source["content"]
        if type(content) is not bytes or len(content) > 65536 or hashlib.sha256(content).hexdigest() != source["sha256"]:
            raise Rejected("source digest mismatch")
        epoch = db.execute("SELECT value FROM meta WHERE key='epoch'").fetchone()[0]
        return SourceSnapshot(source_id, content, source["revision"], source["sha256"],
                              source["grant_id"], source["generation"], epoch)

    def validate_source_snapshot(self, snapshot):
        """Recheck after inference. This cannot retract already observed text."""
        if type(snapshot) is not SourceSnapshot or self.source_snapshot(snapshot.source_id) != snapshot:
            raise Rejected("source changed during answer")

    def validate_source_pair(self, first, second):
        """Validate two current snapshots under ONE non-recursive ownership lock.

        Read-only linearization for cooperating broker users, not containment or
        revocation of previously returned text. Never call a component from here.
        """
        if type(first) is not SourceSnapshot or type(second) is not SourceSnapshot:
            raise Rejected("source changed during answer")
        with self.ownership(), database(self.task_path) as db:
            if (self._source_snapshot(db,first.source_id)!=first or
                    self._source_snapshot(db,second.source_id)!=second):
                raise Rejected("source changed during answer")

    def validate_sources(self, *snapshots):
        """Recheck two or three distinct sources at one cooperating lock boundary.

        No callbacks or component calls: this cannot retract earlier reads.
        The older pair API also permits the same source in both roles.
        """
        if (len(snapshots) not in (2,3) or
                any(type(s) is not SourceSnapshot for s in snapshots) or
                len({s.source_id for s in snapshots})!=len(snapshots)):
            raise Rejected("distinct source snapshots required")
        with self.ownership(), database(self.task_path) as db:
            for snapshot in snapshots:
                if self._source_snapshot(db,snapshot.source_id)!=snapshot:
                    raise Rejected("source changed during answer")

    def quarantine_restore(self):
        """Explicitly mark a known restore; arbitrary undetected file replacement is outside scope."""
        with self.ownership(), database(self.task_path) as db:
            db.execute("UPDATE meta SET value='1' WHERE key='recovery_required'")

    def inspect_state(self, limit=50):
        """Bounded synthetic metadata, never forgotten/revoked memory content.

        Stored outcomes are historical rows, not a fresh provider witness check.
        Use show/reconcile for a selected task's evidence interpretation.
        """
        if type(limit) is not int or not 1 <= limit <= 100:
            raise Rejected("inspection limit must be an integer from 1 through 100")
        with self.ownership(), database(self.task_path) as db:
            current = self._store_current(db)
            grants = [dict(row) for row in db.execute(
                "SELECT id,generation,active,capability FROM grants ORDER BY id LIMIT ?", (limit + 1,))]
            tasks = [dict(row) for row in db.execute("""SELECT id,grant_id,generation,expires,
                desired,outcome AS stored_outcome,issued FROM tasks ORDER BY id LIMIT ?""", (limit + 1,))]
            memory = [dict(row) for row in db.execute("""SELECT m.id,m.grant_id,m.generation,m.forgotten,
                CASE WHEN m.forgotten=0 AND g.active=1 AND g.capability='memory-fixture'
                AND m.generation=g.generation THEN 1 ELSE 0 END AS eligible
                FROM memory m LEFT JOIN grants g ON m.grant_id=g.id ORDER BY m.id LIMIT ?""", (limit + 1,))]
            sources = [dict(row) for row in db.execute("""SELECT s.id,s.revision,s.sha256,s.grant_id,s.generation,
                CASE WHEN g.active=1 AND g.capability IN ('source-fixture','selected-text','selected-calendar','selected-gmail-message','selected-canvas-assignment','selected-canvas-courses','selected-canvas-roster')
                AND s.generation=g.generation THEN 1 ELSE 0 END AS eligible
                FROM sources s LEFT JOIN grants g ON s.grant_id=g.id ORDER BY s.id LIMIT ?""", (limit + 1,))]
            for row in memory + sources:
                row["eligible"] = bool(current and row["eligible"])
            for row in sources:
                acquisition = db.execute("SELECT metadata FROM source_acquisitions WHERE source_id=?", (row["id"],)).fetchone()
                if acquisition:
                    row["acquisition"] = json.loads(acquisition[0])
        sections = {"grants": grants, "tasks": tasks, "memory": memory, "sources": sources}
        return {"adapter": "synthetic-metadata", "recovery_required": not current,
                "limit": limit, "truncated": {name: len(rows) > limit for name, rows in sections.items()},
                **{name: rows[:limit] for name, rows in sections.items()},
                "task_evidence": "stored outcomes only; use show/reconcile for selected evidence",
                "memory_content": "excluded; use authorized recall", "purge": "not-run"}

    def status(self):
        with self.ownership(), database(self.task_path) as db:
            meta = dict(db.execute("SELECT key,value FROM meta"))
            selected = db.execute("SELECT 1 FROM grants WHERE capability='selected-text' LIMIT 1").fetchone() is not None
            calendar = db.execute("SELECT 1 FROM grants WHERE capability='selected-calendar' LIMIT 1").fetchone() is not None
            message = db.execute("SELECT 1 FROM grants WHERE capability='selected-gmail-message' LIMIT 1").fetchone() is not None
            canvas = db.execute("SELECT 1 FROM grants WHERE capability IN ('selected-canvas-assignment','selected-canvas-courses','selected-canvas-roster') LIMIT 1").fetchone() is not None
        return {"mode": "local-prototype" if selected or calendar or message or canvas else "synthetic-only", "booking": "simulated", "graphical_ui": "synthetic-loopback-shell",
                "model": "not-implemented", "speech": "not-implemented", "store": meta,
                "containment": "cooperating advisory lock; no hostile-process isolation",
                "selected_text": "explicit supplied payloads only; no filesystem watch or account" if selected else "none admitted",
                "selected_canvas": "explicit supplied Assignment JSON metadata only; no school account or sync" if canvas else "none admitted",
                "selected_message": "explicit supplied Message JSON snapshots only; no inbox sync or account" if message else "none admitted",
                "selected_calendar": "explicit supplied snapshots only; no calendar sync or account" if calendar else "none admitted"}
