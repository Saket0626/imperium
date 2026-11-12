"""Persistent human-authored synthetic preferences/goals, separate from source facts.

Cooperating broker ownership and grant checks are application controls, not OS
containment. A profile statement records what a human supplied, not world truth.
No model writes, source quotes, account connections, or completed counts exist.
"""
import re
import uuid
import json
from dataclasses import dataclass

from .broker import Rejected, database
from .planning_time import parse_date, TimeFault


@dataclass(frozen=True)
class ProfileSnapshot:
    host: str
    account_id: str
    as_of: str
    epoch: str
    content: bytes
    grant_state: tuple = ()


class PersonalContext:
    def __init__(self, broker):
        self.broker = broker
        with broker.ownership(), database(broker.task_path) as db:
            broker._require_current(db)
            db.executescript('''
                CREATE TABLE IF NOT EXISTS profile_grant_accounts(
                    grant_id TEXT PRIMARY KEY REFERENCES grants(id),
                    host TEXT NOT NULL, account_id TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS confirmed_profile(
                    id TEXT PRIMARY KEY, host TEXT NOT NULL, account_id TEXT NOT NULL,
                    grant_id TEXT NOT NULL REFERENCES grants(id), generation INTEGER NOT NULL,
                    kind TEXT NOT NULL, subject TEXT NOT NULL, text TEXT NOT NULL,
                    valid_from TEXT, valid_until TEXT, supersedes TEXT,
                    superseded INTEGER NOT NULL DEFAULT 0, forgotten INTEGER NOT NULL DEFAULT 0);
                CREATE INDEX IF NOT EXISTS profile_account ON confirmed_profile(host, account_id);
            ''')

    def author(self, host, account_id, grant_id, kind, subject, text,
               valid_from=None, valid_until=None, supersedes=None):
        host, account_id = _account(host, account_id)
        grant_id = _text(grant_id, 80)
        if kind not in ('preference', 'goal') or type(kind) is not str:
            raise Rejected('profile kind')
        subject, text = _text(subject, 80), _text(text, 4096)
        valid_from, valid_until = _window(valid_from, valid_until)
        if supersedes is not None:
            supersedes = _text(supersedes, 80)
        identifier = str(uuid.uuid4())
        with self.broker.ownership(), database(self.broker.task_path) as db:
            self.broker._require_current(db)
            grant = db.execute('SELECT * FROM grants WHERE id=?', (grant_id,)).fetchone()
            if not grant or not grant['active'] or grant['capability'] != 'profile-fixture':
                raise Rejected('profile grant denied')
            binding = db.execute('SELECT host,account_id FROM profile_grant_accounts WHERE grant_id=?', (grant_id,)).fetchone()
            if binding and tuple(binding) != (host, account_id):
                raise Rejected('profile account mismatch')
            if supersedes is not None:
                old = db.execute('SELECT * FROM confirmed_profile WHERE id=?', (supersedes,)).fetchone()
                if (not old or old['host'] != host or old['account_id'] != account_id
                        or old['grant_id'] != grant_id or old['generation'] != grant['generation']
                        or old['forgotten'] or old['superseded']):
                    raise Rejected('profile update target unavailable')
                db.execute('UPDATE confirmed_profile SET superseded=1 WHERE id=?', (supersedes,))
            db.execute('INSERT OR IGNORE INTO profile_grant_accounts VALUES(?,?,?)', (grant_id, host, account_id))
            db.execute('''INSERT INTO confirmed_profile
                (id,host,account_id,grant_id,generation,kind,subject,text,valid_from,valid_until,supersedes)
                VALUES(?,?,?,?,?,?,?,?,?,?,?)''',
                (identifier, host, account_id, grant_id, grant['generation'], kind, subject, text,
                 valid_from, valid_until, supersedes))
        return {'id': identifier, 'standing': 'human-authored', 'authority': 'context-only',
                'world_truth': 'not-verified', 'supersedes': supersedes}

    def applicable(self, host, account_id, as_of):
        host, account_id = _account(host, account_id)
        as_of = _date(as_of)
        if as_of is None:
            raise Rejected('profile as-of date required')
        with self.broker.ownership(), database(self.broker.task_path) as db:
            self.broker._require_current(db)
            return self._eligible(db, host, account_id, as_of)

    def snapshot(self, host, account_id, as_of):
        host, account_id = _account(host, account_id)
        as_of = _date(as_of)
        if as_of is None:
            raise Rejected('profile as-of date required')
        with self.broker.ownership(), database(self.broker.task_path) as db:
            self.broker._require_current(db)
            rows = self._eligible(db, host, account_id, as_of)
            epoch = db.execute("SELECT value FROM meta WHERE key='epoch'").fetchone()[0]
            content = json.dumps({'statements': rows}, sort_keys=True, ensure_ascii=False,
                                 separators=(',', ':')).encode('utf-8')
            grants = db.execute('''SELECT g.id,g.active,g.generation,g.capability FROM grants g
                JOIN profile_grant_accounts a ON a.grant_id=g.id
                WHERE a.host=? AND a.account_id=? ORDER BY g.id''', (host,account_id)).fetchall()
            return ProfileSnapshot(host, account_id, as_of, epoch, content, tuple(tuple(row) for row in grants))

    def validate_snapshot(self, snapshot):
        if type(snapshot) is not ProfileSnapshot:
            raise Rejected('profile snapshot')
        current = self.snapshot(snapshot.host, snapshot.account_id, snapshot.as_of)
        if (current.epoch != snapshot.epoch or current.content != snapshot.content
                or current.grant_state != snapshot.grant_state):
            raise Rejected('profile changed during answer')

    @staticmethod
    def _eligible(db, host, account_id, as_of):
        rows = db.execute('''SELECT p.* FROM confirmed_profile p
            JOIN grants g ON p.grant_id=g.id
            JOIN profile_grant_accounts a ON a.grant_id=p.grant_id
            WHERE p.host=? AND p.account_id=? AND a.host=p.host AND a.account_id=p.account_id
            AND g.active=1 AND g.capability='profile-fixture' AND p.generation=g.generation
            AND p.forgotten=0 AND p.superseded=0
            AND (p.valid_from IS NULL OR p.valid_from<=?)
            AND (p.valid_until IS NULL OR p.valid_until>=?) ORDER BY p.id LIMIT 101''',
            (host, account_id, as_of, as_of)).fetchall()
        if len(rows) > 100:
            raise Rejected('profile result cap')
        return [{**dict(row), 'standing': 'human-authored', 'authority': 'context-only',
                 'world_truth': 'not-verified'} for row in rows]

    def forget(self, host, account_id, identifier):
        host, account_id = _account(host, account_id)
        identifier = _text(identifier, 80)
        with self.broker.ownership(), database(self.broker.task_path) as db:
            self.broker._require_current(db)
            db.execute('UPDATE confirmed_profile SET forgotten=1 WHERE id=? AND host=? AND account_id=?',
                       (identifier, host, account_id))
        return {'id': identifier, 'retrieval': 'excluded', 'purge': 'not-run'}


def _text(value, cap):
    if type(value) is not str or not value.strip() or any(c in value for c in ('\x00', '\r', '\n')):
        raise Rejected('profile text')
    try:
        if len(value.encode('utf-8')) > cap:
            raise Rejected('profile text bound')
    except UnicodeError:
        raise Rejected('profile text') from None
    return value


def _account(host, account_id):
    host, account_id = _text(host, 120), _text(account_id, 80)
    if any(not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', label)
           for label in host.split('.')):
        raise Rejected('profile canonical host required')
    return host, account_id


def _date(value):
    if value is None:
        return None
    try:
        return parse_date(value).isoformat()
    except TimeFault:
        raise Rejected('profile date') from None


def _window(start, end):
    start, end = _date(start), _date(end)
    if start is not None and end is not None and start > end:
        raise Rejected('profile interval')
    return start, end
