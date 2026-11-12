"""Explicit reusable absolute UTC exclusions. No automatic planner or AI use.

A saved row is caller preference, not verified unavailability or a calendar event.
Every reuse requires exact current proof. Revocation excludes retrieval only;
retained rows, backups and returned references remain. Cooperating host checks
are point-in-time, not hostile-same-user identity or OS containment.
"""
import hashlib
import uuid
import sqlite3
from contextlib import closing
from datetime import timedelta
from .broker import database
from .day_plan import parse_work_exclusion
from .local_user_memory import LocalUserMemory, _id, _text
from .runtime import RuntimeFault

PROFILE = 'explicit-absolute-work-preferences-v1'
SCOPE = 'absolute-UTC-window; explicit selection required for every proposal'
RETENTION = 'At most 64 retained preferences including revoked and old-epoch rows. Revocation excludes retrieval; it does not purge bytes or reclaim capacity.'
_FIELDS = {'id','note_id','store_epoch','kind','text','start','end'}


class PlanningPreferences:
    def __init__(self, broker):
        self.broker = broker

    @staticmethod
    def _prepare(broker, db):
        epoch = LocalUserMemory._prepare(broker, db)
        db.execute('''CREATE TABLE IF NOT EXISTS local_planning_preferences(
            id TEXT PRIMARY KEY, note_id TEXT NOT NULL REFERENCES local_user_statements(id),
            store_epoch TEXT NOT NULL, kind TEXT NOT NULL, note_sha256 TEXT NOT NULL,
            start TEXT NOT NULL, end TEXT NOT NULL, revoked INTEGER NOT NULL DEFAULT 0
            CHECK(revoked IN (0,1)))''')
        db.execute('''CREATE UNIQUE INDEX IF NOT EXISTS active_local_work_preference
            ON local_planning_preferences(note_id,store_epoch,start,end) WHERE revoked=0''')
        return epoch

    @staticmethod
    def _input(note_id, store_epoch, kind, text, start, end):
        note_id, store_epoch, text = _id(note_id), _id(store_epoch), _text(text)
        if type(kind) is not str or kind not in ('preference','goal'):raise ValueError()
        parse_work_exclusion(dict(start=start,end=end))
        return dict(note_id=note_id,store_epoch=store_epoch,kind=kind,text=text,start=start,end=end)

    @staticmethod
    def _note(db, fields):
        row = db.execute('SELECT * FROM local_user_statements WHERE id=?', (fields['note_id'],)).fetchone()
        if (not row or row['forgotten'] != 0 or row['store_epoch'] != fields['store_epoch']
                or row['kind'] != fields['kind'] or row['text'] != fields['text']):raise ValueError()

    @staticmethod
    def _receipt(status, epoch, records, change='none', target=None):
        return dict(status=status,profile=PROFILE,store_epoch=epoch,records=records,
            scope=SCOPE,authority='caller-entered-preference-only',model_use=False,
            automatic_use=False,effects=[],local_change=change,target_id=target,retention=RETENTION)

    def save(self, note_id, store_epoch, kind, text, start, end, now, current):
        """Host clock/current callback required; no client-clock authority."""
        failure = 'planning-preference-save-not-applied'
        try:
            fields = self._input(note_id,store_epoch,kind,text,start,end)
            if not callable(now) or not callable(current):raise ValueError()
            with self.broker.ownership(), database(self.broker.task_path) as db:
                LocalUserMemory._begin(db)
                epoch = self._prepare(self.broker,db)
                if epoch != store_epoch:raise ValueError()
                self._note(db,fields)
                instant = now()
                parse_work_exclusion(dict(start=start,end=end),instant,instant+timedelta(hours=24))
                current()
                existing=db.execute('SELECT id FROM local_planning_preferences WHERE note_id=? AND store_epoch=? AND start=? AND end=? AND revoked=0',
                    (note_id,epoch,start,end)).fetchone()
                if existing:
                    row=self._stored(db,dict(id=existing['id'],**fields))
                    result=self._receipt('planning-preference-already-saved',epoch,[row])
                else:
                    if db.execute('SELECT COUNT(*) FROM local_planning_preferences').fetchone()[0] >= 64:raise ValueError()
                    identifier = str(uuid.uuid4())
                    db.execute('INSERT INTO local_planning_preferences VALUES(?,?,?,?,?,?,?,0)',
                        (identifier,note_id,epoch,kind,hashlib.sha256(text.encode('utf-8')).hexdigest(),start,end))
                    result = self._receipt('planning-preference-saved',epoch,[dict(id=identifier,**fields)],'saved')
                current()
                failure = 'planning-preference-unavailable-or-outcome-unknown'
            return result
        except Exception:
            pass
        # Includes lost receipt/post-commit close failures. Inspect; never retry automatically.
        raise RuntimeFault(failure) from None

    def _stored(self, db, fields):
        if type(fields) is not dict or set(fields) != _FIELDS:raise ValueError()
        identifier = _id(fields['id'])
        validated = self._input(**{k:v for k,v in fields.items() if k!='id'})
        self.broker._require_current(db)
        epoch = db.execute("SELECT value FROM meta WHERE key='epoch'").fetchone()[0]
        if epoch != validated['store_epoch']:raise ValueError()
        self._note(db,validated)
        row = db.execute('SELECT * FROM local_planning_preferences WHERE id=?',(identifier,)).fetchone()
        if (not row or row['revoked'] != 0 or any(row[k] != validated[k] for k in ('note_id','store_epoch','kind','start','end'))
                or row['note_sha256'] != hashlib.sha256(validated['text'].encode('utf-8')).hexdigest()):raise ValueError()
        return dict(id=identifier,**validated)

    def read(self):
        try:
            with self.broker.ownership(), database(self.broker.task_path) as db:
                epoch = self._prepare(self.broker,db)
                rows = db.execute('''SELECT p.*, n.text FROM local_planning_preferences p
                    JOIN local_user_statements n ON n.id=p.note_id
                    WHERE p.revoked=0 AND p.store_epoch=? AND n.store_epoch=? AND n.forgotten=0
                    ORDER BY p.rowid LIMIT 65''',(epoch,epoch)).fetchall()
                if len(rows)>64:raise ValueError()
                records=[self._stored(db,{k:r[k] for k in _FIELDS}) for r in rows]
                return self._receipt('planning-preference-list',epoch,records)
        except Exception:
            pass
        raise RuntimeFault('planning-preference-unavailable-or-changed') from None

    def revoke(self, fields):
        failure = 'planning-preference-revoke-not-applied'
        try:
            with self.broker.ownership(), database(self.broker.task_path) as db:
                LocalUserMemory._begin(db)
                epoch = self._prepare(self.broker,db)
                row = self._stored(db,fields)
                changed=db.execute('UPDATE local_planning_preferences SET revoked=1 WHERE id=? AND revoked=0',(row['id'],))
                if changed.rowcount!=1:raise ValueError()
                result=self._receipt('planning-preference-revoked',epoch,[],'retrieval-excluded',row['id'])
                failure = 'planning-preference-unavailable-or-outcome-unknown'
            return result
        except Exception:
            pass
        raise RuntimeFault(failure) from None

    def review_exclusion(self, fields):
        """Return a read-only revalidation closure without retaining note text."""
        if type(fields) is not dict or set(fields)!=_FIELDS:raise ValueError()
        identifiers = {key:fields[key] for key in _FIELDS-{'text'}}
        digest = hashlib.sha256(_text(fields['text']).encode('utf-8')).hexdigest()

        def current():
            with self.broker.ownership(), closing(sqlite3.connect(
                    self.broker.task_path.as_uri()+'?mode=ro',uri=True,timeout=0)) as db:
                db.row_factory=sqlite3.Row
                db.execute('PRAGMA query_only=ON').close()
                with closing(db.execute('SELECT text FROM local_user_statements WHERE id=?',
                                        (identifiers['note_id'],))) as cursor:
                    row = cursor.fetchone()
                if not row or hashlib.sha256(row['text'].encode('utf-8')).hexdigest()!=digest:raise ValueError()
                record = self._stored(db,dict(identifiers,text=row['text']))
                return {key:record[key] for key in ('start','end')}

        return current

    def plan(self, fields, planner, current):
        """Explicit one-proposal reuse. Never called by ordinary reviewed planning.

        Guard executes under LocalUserMemory's existing ownership, without nested
        ownership or writes. No ownership/transaction spans the planner callback.
        """
        try:
            # Freeze caller data before callbacks; no shared mutable proof authority.
            if type(fields) is not dict or set(fields)!=_FIELDS:raise ValueError()
            selected=dict(fields)
            if not callable(planner) or not callable(current):raise ValueError()
            def guard():
                current()
                with closing(sqlite3.connect(self.broker.task_path.as_uri()+'?mode=ro',uri=True,timeout=0)) as db:
                    db.row_factory=sqlite3.Row
                    with closing(db.execute('PRAGMA query_only=ON')):pass
                    with closing(db.execute('PRAGMA query_only')) as cursor:
                        if cursor.fetchone()[0]!=1:raise ValueError()
                    self._stored(db,selected)
            result=LocalUserMemory(self.broker).window_plan(selected['note_id'],selected['store_epoch'],
                selected['kind'],selected['text'],selected['start'],selected['end'],planner,guard)
            return dict(status='saved-work-exclusion-plan',
                preference=self._receipt('planning-preference-selected',selected['store_epoch'],[selected]),
                proposal=result,effects=[])
        except Exception:
            pass
        raise RuntimeFault('planning-preference-plan-unavailable-or-changed') from None
