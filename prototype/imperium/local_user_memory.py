"""Explicit caller-authored LOCAL statements, separate from synthetic profiles.

No inference, source admission, account identity or model-context ingestion. Clear
conversation/Stop cannot undo committed writes. Forget excludes retrieval only;
SQL bytes, backups and already-returned references may retain the statement.
"""
import uuid
import sqlite3
import json
from contextlib import closing

from .broker import Busy, Rejected, database
from .runtime import RuntimeFault

class _Invalid(ValueError):
    pass


class _ForgetMismatch(ValueError):
    pass


class _ReplaceMismatch(ValueError):
    pass


class _Limit(Exception):
    pass


PROFILE = 'local-user-statements-v1'
RETENTION = 'Local store until explicit exclusion; exclusion is not physical purge. Clear chat does not forget memory. At most 100 retained statements, including excluded ones; exclusion does not free this limit.'
PLAN_DISCLOSURE = 'This statement is shown beside the reviewed plan for this response only. It was not sent to AI or applied to scheduling. No duration, deadline, priority, completion or fixed interval was inferred from it. Nothing was scheduled or sent.'

WINDOW_DISCLOSURE = 'Only the UTC window you entered was applied to flexible reviewed work for this proposal. It was not inferred from the statement; fixed events, deadlines and priorities were not changed. This is not a calendar event or verified unavailability. Nothing was saved, scheduled or sent.'


def _id(value):
    try:
        if type(value) is str and str(uuid.UUID(value)) == value:
            return value
    except ValueError:
        pass
    raise _Invalid()


def _text(value):
    try:
        if (type(value) is str and value and not all(c == ' ' for c in value)
                and not any(ord(c) < 32 or 0x7f <= ord(c) <= 0x9f or c in '\u2028\u2029' for c in value)
                and 1 <= len(value.encode('utf-8')) <= 512):
            return value
    except UnicodeError:
        pass
    raise _Invalid()


_PROFESSOR_SIGNOFF_PREFIX = "Professor email sign-off:"


def _professor_signoffs(records):
    for row in records:
        if row["kind"] != "preference" or not row["text"].casefold().startswith(_PROFESSOR_SIGNOFF_PREFIX.casefold()):
            continue
        text = row["text"][len(_PROFESSOR_SIGNOFF_PREFIX):].strip()
        if text and text.isprintable() and len(text.encode("utf-8")) <= 80:
            yield row, text


class LocalUserMemory:
    def __init__(self, broker):
        self.broker = broker

    def plan(self, identifier, store_epoch, kind, text, planner, current=None):
        """One explicitly selected current statement beside an independent plan.

        The planner receives no statement. One query-only connection detects
        other-connection changes, conservatively including unrelated changes.
        No transaction/ownership is held during the callback. Returned references
        retain text; cooperating locks are not same-user or OS containment.
        """
        try:
            identifier, store_epoch = _id(identifier), _id(store_epoch)
            text = _text(text)
            if (type(kind) is not str or kind not in ('preference', 'goal') or not callable(planner)
                    or (current is not None and not callable(current))):
                raise _Invalid()
            # Initialize the existing planning schema BEFORE recording a version.
            from .reviewed_obligations import ReviewedObligations
            ReviewedObligations(self.broker)
            path = self.broker.task_path
            def identity():
                state = path.stat()
                return state.st_dev, state.st_ino
            initial_identity = identity()
            with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True, timeout=0, isolation_level=None)) as db:
                db.row_factory = sqlite3.Row
                def rows(connection, sql, parameters=()):
                    with closing(connection.execute(sql, parameters)) as cursor:
                        return cursor.fetchall()
                rows(db, 'PRAGMA query_only=ON')
                if rows(db, 'PRAGMA query_only')[0][0] != 1:
                    raise ValueError()
                def selected(connection):
                    self.broker._require_current(connection)
                    epoch = _id(rows(connection,"SELECT value FROM meta WHERE key='epoch'")[0][0])
                    found = rows(connection,'SELECT store_epoch,kind,text,forgotten FROM local_user_statements WHERE id=?', (identifier,))
                    row = found[0] if found else None
                    if (epoch != store_epoch or row is None or row['store_epoch'] != epoch
                            or row['forgotten'] != 0 or row['kind'] != kind or row['text'] != text):
                        raise ValueError()
                    return self._result('local-memory-selected', epoch,
                        [dict(id=identifier, kind=kind, text=text)], target=identifier)
                def version():
                    found = rows(db, 'PRAGMA data_version')
                    row = found[0] if len(found) == 1 else None
                    if row is None or len(row) != 1 or type(row[0]) is not int or row[0] < 0:
                        raise ValueError()
                    return row[0]
                with self.broker.ownership():
                    statement, baseline = selected(db), version()
                    if current is not None:current()
                    if db.in_transaction or identity() != initial_identity:
                        raise ValueError()
                plan = planner()
                keys = {'status','reply','tool','data','authority','effects','history_scope'}
                if (type(plan) is not dict or set(plan) != keys or plan['status'] != 'answered'
                        or plan['tool'] != 'day.reviewed' or plan['authority'] != 'read-only-tools'
                        or plan['effects'] != [] or type(plan['effects']) is not list
                        or plan['history_scope'] != 'explicit host plan; no model or history mutation'
                        or type(plan['reply']) is not str or '\x00' in plan['reply']
                        or not 1 <= len(plan['reply'].encode('utf-8')) <= 24000
                        or type(plan['data']) is not dict
                        or len(json.dumps(plan, ensure_ascii=False, allow_nan=False).encode('utf-8')) > 65536):
                    raise ValueError()
                with self.broker.ownership():
                    with database(path) as fresh:
                        current_statement = selected(fresh)
                    if (current_statement != statement or version() != baseline or db.in_transaction
                            or db.total_changes != 0 or identity() != initial_identity):
                        raise ValueError()
                    if current is not None:current()
                    result = dict(status='local-memory-plan', profile='selected-local-plan-v1',
                        statement=statement, plan=plan, model_use=False,
                        allocation_uses_statement=False, selection_scope='this-response-only',
                        effects=[], schedule_eligible=False, disclosure=PLAN_DISCLOSURE)
            return result
        except Exception:
            pass
        raise RuntimeFault('local-memory-plan-unavailable-or-changed') from None

    def window_plan(self, identifier, store_epoch, kind, text, start, end, planner, current):
        """Apply caller-entered fields for one proposal; do not infer from text."""
        try:
            from .day_plan import parse_work_exclusion
            window = dict(start=start, end=end)
            left, right = parse_work_exclusion(window)
            if not callable(current):raise ValueError()
            def applied():
                result = planner(dict(window))
                data = result['data']
                proposal = data['proposal']
                if (data.get('work_exclusion') != window or type(proposal) is not dict
                        or proposal.get('work_exclusion') != window or type(proposal.get('blocks')) is not list):
                    raise ValueError()
                from .planning_time import parse_instant
                for block in proposal['blocks']:
                    if (type(block) is not dict or set(block) != {'id','title','start','end','kind'}
                            or type(block['id']) is not str or type(block['title']) is not str
                            or block['kind'] not in ('work','fixed')):
                        raise ValueError()
                    first, last = parse_instant(block['start'],None), parse_instant(block['end'],None)
                    if first >= last or (block['kind']=='work' and first < right and last > left):
                        raise ValueError()
                return result
            result = self.plan(identifier, store_epoch, kind, text, applied, current=current)
            result.update(status='local-memory-window-plan', profile='selected-work-exclusion-v1',
                allocation_uses_explicit_window=True, work_exclusion=window, persisted=False,
                disclosure=WINDOW_DISCLOSURE)
            return result
        except Exception:
            pass
        raise RuntimeFault('local-memory-window-plan-unavailable-or-changed') from None

    @staticmethod
    def _prepare(broker, db):
        broker._require_current(db)
        epoch = _id(db.execute("SELECT value FROM meta WHERE key='epoch'").fetchone()[0])
        db.execute('''CREATE TABLE IF NOT EXISTS local_user_statements(
            id TEXT PRIMARY KEY, store_epoch TEXT NOT NULL, kind TEXT NOT NULL,
            text TEXT NOT NULL CHECK(length(CAST(text AS BLOB)) BETWEEN 1 AND 512
                AND instr(text,char(0))=0 AND instr(text,char(10))=0 AND instr(text,char(13))=0),
            forgotten INTEGER NOT NULL DEFAULT 0 CHECK(forgotten IN (0,1)),
            CHECK(kind IN ('preference','goal')))''')
        db.execute('''CREATE TABLE IF NOT EXISTS local_user_supersessions(
            old_id TEXT PRIMARY KEY REFERENCES local_user_statements(id),
            new_id TEXT NOT NULL UNIQUE REFERENCES local_user_statements(id),
            store_epoch TEXT NOT NULL, CHECK(old_id<>new_id))''')
        return epoch

    @staticmethod
    def _begin(db):
        try:
            db.execute('BEGIN IMMEDIATE')
        except sqlite3.OperationalError as error:
            if str(error) in ('database is locked', 'database table is locked'):
                raise Busy('local-memory-busy') from None
            raise

    @staticmethod
    def _result(status, epoch, records, change='none', target=None):
        return dict(status=status, profile=PROFILE, store_epoch=epoch,
            scope='this-local-Imperium-state', authority='caller-authored-context-only',
            world_truth='not-verified', completion='not-tracked', local_change=change,
            records=records, target_id=target, retention=RETENTION,
            model_use=False, external_effects=[])

    def save(self, kind, text):
        return self._save(kind, text)

    def reaffirm_preference(self, text, source_current):
        return self._save("preference", text, source_current=source_current)

    def _save(self, kind, text, *, source_current=None):
        result = None
        failure = 'local-memory-unavailable-or-outcome-unknown'
        try:
            if type(kind) is not str or kind not in ('preference', 'goal'):
                raise _Invalid()
            text = _text(text)
            with self.broker.ownership(), database(self.broker.task_path) as db:
                self._begin(db)
                epoch = self._prepare(self.broker, db)
                if source_current is not None:
                    if source_current(epoch) is not True:
                        raise _Invalid()
                    existing = db.execute(
                        "SELECT id, forgotten FROM local_user_statements WHERE store_epoch=? AND kind=? "
                        "AND text=? ORDER BY forgotten, rowid LIMIT 1", (epoch, kind, text),
                    ).fetchone()
                    if existing is not None:
                        if existing["forgotten"]:
                            raise _Invalid()
                        return self._result("local-memory-already-saved", epoch,
                                            [dict(id=existing["id"], kind=kind, text=text)])
                # Retained forgotten/old-epoch rows count too: no unbounded tombstones.
                if db.execute('SELECT COUNT(*) FROM local_user_statements').fetchone()[0] >= 100:
                    raise _Limit()
                identifier = str(uuid.uuid4())
                db.execute('INSERT INTO local_user_statements VALUES(?,?,?,?,0)',
                           (identifier, epoch, kind, text))
                result = self._result('local-memory-saved', epoch,
                    [dict(id=identifier, kind=kind, text=text)], 'saved')
            return result
        except _Invalid:
            failure = 'local-memory-invalid-not-applied'
        except Rejected:
            failure = 'local-memory-store-not-applied'
        except _Limit:
            failure = 'local-memory-retention-limit'
        except Busy:
            failure = 'local-memory-busy-not-applied'
        except Exception:
            pass
        raise RuntimeFault(failure) from None

    def preference_history(self, identifier, store_epoch, kind, text):
        """Count predecessors of one active preference without reading their text."""
        try:
            identifier, store_epoch, text = _id(identifier), _id(store_epoch), _text(text)
            if kind != "preference":
                raise ValueError()
            with self.broker.ownership(), database(self.broker.task_path) as db:
                db.execute("BEGIN")
                self.broker._require_current(db)
                epoch = db.execute("SELECT value FROM meta WHERE key='epoch'").fetchone()[0]
                current = db.execute(
                    "SELECT 1 FROM local_user_statements WHERE id=? AND store_epoch=? "
                    "AND kind=? AND text=? AND forgotten=0", (identifier, epoch, kind, text),
                ).fetchone()
                if epoch != store_epoch or current is None:
                    raise ValueError()
                seen = {identifier}
                revision = identifier
                while True:
                    links = db.execute(
                        "SELECT s.old_id, s.store_epoch, n.store_epoch, n.kind, n.forgotten "
                        "FROM local_user_supersessions AS s LEFT JOIN local_user_statements AS n ON n.id=s.old_id "
                        "WHERE s.new_id=? LIMIT 2", (revision,),
                    ).fetchall()
                    if not links:
                        break
                    if len(links) != 1:
                        raise ValueError()
                    previous, link_epoch, note_epoch, note_kind, forgotten = links[0]
                    previous = _id(previous)
                    if (previous in seen or len(seen) >= 100 or link_epoch != epoch
                            or note_epoch != epoch or note_kind != kind or forgotten != 1):
                        raise ValueError()
                    seen.add(previous)
                    revision = previous
                return {"status": "local-memory-preference-history", "revision_count": len(seen)}
        except Exception:
            pass
        raise RuntimeFault("local-memory-history-unavailable") from None

    def read(self):
        try:
            with self.broker.ownership(), database(self.broker.task_path) as db:
                epoch = self._prepare(self.broker, db)
                rows = db.execute('''SELECT id,kind,text FROM local_user_statements
                    WHERE forgotten=0 AND store_epoch=? ORDER BY rowid LIMIT 101''', (epoch,)).fetchall()
                if len(rows) > 100:
                    raise ValueError()
                records = []
                for row in rows:
                    if type(row['kind']) is not str or row['kind'] not in ('preference', 'goal'):
                        raise ValueError()
                    records.append(dict(id=_id(row['id']), kind=row['kind'], text=_text(row['text'])))
                return self._result('local-memory-list', epoch, records)
        except Exception:
            pass
        raise RuntimeFault('local-memory-unavailable-or-outcome-unknown') from None

    def professor_email_signoff_preferences(self):
        memory = self.read()
        return {**memory, "records": [row for row, _ in _professor_signoffs(memory["records"])]}

    def professor_email_signoff(self):
        """Return one explicitly saved professor-email preference, without unrelated memory."""
        memory = self.read()
        matches = list(_professor_signoffs(memory["records"]))
        if len(matches) != 1:
            return {"status": "professor-signoff-ambiguous" if matches else "professor-signoff-missing"}
        row, text = matches[0]
        return {"status": "professor-signoff", "id": row["id"], "store_epoch": memory["store_epoch"],
                "text": text}

    def correct_professor_email_signoff(self, identifier, store_epoch, text, new_text):
        """Supersede the exact reviewed preference using the local memory replacement path."""
        try:
            new_text = _text(new_text)
            if new_text != new_text.strip() or not new_text.isprintable() or len(new_text.encode("utf-8")) > 80:
                raise _Invalid()
        except _Invalid:
            raise RuntimeFault("local-memory-invalid-not-applied") from None
        memory = self.read()
        matches = list(_professor_signoffs(memory["records"]))
        if memory["store_epoch"] != store_epoch or len(matches) != 1:
            return {"status": "professor-signoff-stale"}
        row, current = matches[0]
        if row["id"] != identifier or current != text:
            return {"status": "professor-signoff-stale"}
        if new_text == current:
            return {"status": "professor-signoff-unchanged"}
        self.replace(identifier, store_epoch, "preference", row["text"],
                     _PROFESSOR_SIGNOFF_PREFIX + " " + new_text, require_unique_professor_signoff=True)
        return {"status": "professor-signoff-replaced", "text": new_text}

    def forget(self, identifier, store_epoch, kind, text):
        failure = 'local-memory-unavailable-or-outcome-unknown'
        try:
            identifier, store_epoch = _id(identifier), _id(store_epoch)
            if type(kind) is not str or kind not in ('preference', 'goal'):
                raise _Invalid()
            text = _text(text)
            with self.broker.ownership(), database(self.broker.task_path) as db:
                epoch = self._prepare(self.broker, db)
                if epoch != store_epoch:
                    raise _ForgetMismatch()
                row = db.execute('SELECT store_epoch,forgotten,kind,text FROM local_user_statements WHERE id=?', (identifier,)).fetchone()
                if not row or row['store_epoch'] != epoch or row['forgotten'] != 0 or row['kind'] != kind or row['text'] != text:
                    raise _ForgetMismatch()
                db.execute('UPDATE local_user_statements SET forgotten=1 WHERE id=?', (identifier,))
                result = self._result('local-memory-forgotten', epoch, [], 'retrieval-excluded', identifier)
            return result
        except _Invalid:
            failure = 'local-memory-invalid-not-applied'
        except _ForgetMismatch:
            failure = 'local-memory-forget-not-applied'
        except Rejected:
            failure = 'local-memory-store-not-applied'
        except Busy:
            failure = 'local-memory-busy-not-applied'
        except Exception:
            pass
        raise RuntimeFault(failure) from None


    def replace(self, identifier, store_epoch, kind, text, new_text, *, require_unique_professor_signoff=False):
        """Atomically supersede one exact current note; preserve both byte strings.

        This creates a new retained row and excludes the old one. No undo, purge,
        AI use, action authority, account identity or implicit kind change.
        """
        failure = 'local-memory-unavailable-or-outcome-unknown'
        try:
            identifier, store_epoch = _id(identifier), _id(store_epoch)
            if type(kind) is not str or kind not in ('preference', 'goal'):
                raise _Invalid()
            text, new_text = _text(text), _text(new_text)
            if new_text == text:
                raise _Invalid()
            with self.broker.ownership(), database(self.broker.task_path) as db:
                self._begin(db)
                epoch = self._prepare(self.broker, db)
                if epoch != store_epoch:
                    raise _ReplaceMismatch()
                row = db.execute('SELECT * FROM local_user_statements WHERE id=?', (identifier,)).fetchone()
                if (not row or row['store_epoch'] != epoch or row['forgotten'] != 0
                        or row['kind'] != kind or row['text'] != text):
                    raise _ReplaceMismatch()
                if require_unique_professor_signoff:
                    active = db.execute(
                        "SELECT id,kind,text FROM local_user_statements WHERE forgotten=0 AND store_epoch=?",
                        (epoch,),
                    )
                    matches = list(_professor_signoffs(active))
                    if len(matches) != 1 or matches[0][0]["id"] != identifier:
                        raise _ReplaceMismatch()
                if db.execute('SELECT COUNT(*) FROM local_user_statements').fetchone()[0] >= 100:
                    raise _Limit()
                new_id = str(uuid.uuid4())
                if new_id == identifier:
                    raise ValueError()
                db.execute('INSERT INTO local_user_statements VALUES(?,?,?,?,0)',
                           (new_id, epoch, kind, new_text))
                changed = db.execute('UPDATE local_user_statements SET forgotten=1 WHERE id=? AND forgotten=0', (identifier,))
                if changed.rowcount != 1:
                    raise _ReplaceMismatch()
                db.execute('INSERT INTO local_user_supersessions VALUES(?,?,?)', (identifier, new_id, epoch))
                result = self._result('local-memory-replaced', epoch,
                    [dict(id=new_id, kind=kind, text=new_text)], 'superseded', identifier)
            return result
        except _Invalid:
            failure = 'local-memory-invalid-not-applied'
        except _ReplaceMismatch:
            failure = 'local-memory-replace-not-applied'
        except Rejected:
            failure = 'local-memory-store-not-applied'
        except _Limit:
            failure = 'local-memory-retention-limit'
        except Busy:
            failure = 'local-memory-busy-not-applied'
        except Exception:
            pass
        raise RuntimeFault(failure) from None
