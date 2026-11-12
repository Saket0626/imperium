"""Explicit source-quoted planning admissions in the current local fixture store.

There is no account partition or connector provenance here. A human planning
label is not source truth, signup confirmation, completion, or action authority.
All source revalidation and writes share cooperating broker ownership.
"""
from datetime import date, datetime, timezone
import hmac
import json
import uuid
import unicodedata

from .broker import Rejected, database

_CITATION_KEYS = {'source_id','revision','sha256','grant_generation','start','end','offset_basis'}


def validate_citation(snapshot, citation, quote):
    if (snapshot.revision in {"selected-canvas-assignment-v1", "canvas-api-response-v1"}
            or snapshot.source_id.startswith(("canvas:", "canvas-api:"))):
        raise Rejected("review Canvas admission requires dedicated field context")
    if snapshot.revision == 'selected-gmail-message-v1':
        from .gmail_citation import validate_gmail_citation
        result=validate_gmail_citation(snapshot,citation,quote)
        if result['status']!='gmail-citation':
            raise Rejected('review message citation '+result['reason'])
        return
    if type(citation) is not dict or set(citation) != _CITATION_KEYS:
        raise Rejected('review citation format')
    if type(quote) is not str or not quote.strip() or '\x00' in quote:
        raise Rejected('review quote')
    try:
        raw = quote.encode('utf-8')
    except UnicodeError:
        raise Rejected('review quote') from None
    if not 1 <= len(raw) <= 768:
        raise Rejected('review quote bound')
    start, end = citation['start'], citation['end']
    if (type(start) is not int or type(end) is not int or not 0 <= start < end <= len(snapshot.content)
            or citation['offset_basis'] != 'utf8-bytes' or snapshot.content[start:end] != raw
            or type(citation['grant_generation']) is not int
            or citation['grant_generation'] != snapshot.generation
            or citation['source_id'] != snapshot.source_id or citation['revision'] != snapshot.revision
            or citation['sha256'] != snapshot.sha256):
        raise Rejected('review citation stale or mismatched')


def _identifier(value):
    try:
        if type(value) is not str or str(uuid.UUID(value)) != value:
            raise ValueError()
    except (ValueError, AttributeError):
        raise Rejected('review identity') from None
    return value


def validate_work_estimate(value):
    keys={'id','expected_minutes','minutes','source_sha256','generation'}
    if type(value) is not dict or value.keys()!=keys:
        raise Rejected('work estimate fields')
    _identifier(value['id'])
    if (any(type(value[key]) is not int or not 1<=value[key]<=2880 for key in ('expected_minutes','minutes')) or
            value['minutes']==value['expected_minutes'] or type(value['generation']) is not int or
            not 1<=value['generation']<2**53 or type(value['source_sha256']) is not str or
            len(value['source_sha256'])!=64 or any(ch not in '0123456789abcdef' for ch in value['source_sha256'])):
        raise Rejected('work estimate bounds')
    return dict(value)


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def _decision_fields(value):
    from .planning_time import parse_date
    fields={'date','title','options','selected','rationale'}
    if type(value) is not dict or set(value) not in (fields,fields|{'support'}):
        raise Rejected('review decision fields')
    if 'support' in value:
        support=value['support']
        if (type(support) is not dict or set(support)!={'id','source_sha256','generation'} or
                type(support['source_sha256']) is not str or len(support['source_sha256'])!=64 or
                any(char not in '0123456789abcdef' for char in support['source_sha256']) or
                type(support['generation']) is not int or support['generation']<1):
            raise Rejected('review decision support')
        _identifier(support['id'])
    def valid_text(text, limit, multiline=False):
        return (type(text) is str and text.strip() and len(text.encode('utf-8'))<=limit and
                all(unicodedata.category(char) not in ('Cc','Cf','Cs') or multiline and char=='\n'
                    for char in text))
    try:
        parse_date(value['date'])
        options=value['options']
        if (not valid_text(value['title'],120) or not valid_text(value['rationale'],1024,True) or
                type(options) is not list or len(options)!=2 or not all(valid_text(text,256) for text in options) or
                options[0].strip()==options[1].strip() or type(value['selected']) is not int or
                value['selected'] not in (0,1)):
            raise ValueError()
    except (ValueError,UnicodeError):
        raise Rejected('review decision values') from None
    return _json(value)


def _decision_id(epoch, review_id, value, supersedes=None):
    key=review_id+'|'+value if supersedes is None else review_id+'|'+supersedes+'|'+value
    return str(uuid.uuid5(uuid.UUID(epoch),key))


def _resolution_timestamp(value):
    try:
        timestamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if timestamp.tzinfo != timezone.utc or timestamp.isoformat(timespec='seconds').replace('+00:00','Z') != value:
            raise ValueError()
    except (AttributeError, TypeError, ValueError):
        raise Rejected('review response resolution timestamp') from None


class ReviewedObligations:
    def __init__(self, broker, *, initialize=True):
        self.broker = broker
        if not initialize:
            return
        with broker.ownership(), database(broker.task_path) as db:
            broker._require_current(db)
            db.execute('''CREATE TABLE IF NOT EXISTS reviewed_obligations(
                id TEXT PRIMARY KEY, source_id TEXT NOT NULL, grant_id TEXT NOT NULL,
                generation INTEGER NOT NULL, revision TEXT NOT NULL, sha256 TEXT NOT NULL,
                store_epoch TEXT NOT NULL, citation TEXT NOT NULL, quote TEXT NOT NULL,
                human TEXT NOT NULL, forgotten INTEGER NOT NULL DEFAULT 0)''')
            columns={row[1] for row in db.execute('PRAGMA table_info(reviewed_obligations)')}
            if 'projection_key' not in columns:
                db.execute('ALTER TABLE reviewed_obligations ADD COLUMN projection_key TEXT')
            db.execute('CREATE UNIQUE INDEX IF NOT EXISTS reviewed_projection_key ON reviewed_obligations(projection_key)')
            from .projection_review import initialize
            initialize(db)
            if 'canvas_key' not in columns:
                db.execute('ALTER TABLE reviewed_obligations ADD COLUMN canvas_key TEXT')
            db.execute('CREATE UNIQUE INDEX IF NOT EXISTS reviewed_canvas_key ON reviewed_obligations(canvas_key)')
            from .canvas_review import initialize as initialize_canvas
            initialize_canvas(db)

    def inspect(self, limit=50):
        if type(limit) is not int or not 1 <= limit <= 100:
            raise Rejected('review inspect bound')
        with self.broker.ownership(), database(self.broker.task_path) as db:
            self.broker._require_current(db)
            exists = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='reviewed_obligations'").fetchone()
            rows = db.execute('SELECT id,source_id,forgotten FROM reviewed_obligations ORDER BY rowid LIMIT ?',
                              (limit+1,)).fetchall() if exists else []
        return {'items':[dict(row) for row in rows[:limit]], 'limit':limit, 'truncated':len(rows)>limit,
                'scope':'current local supplied-source store; no account partition',
                'retention':'metadata only; not content eligibility; forgotten bytes not purged'}

    def admit_canvas(self, review_id, evidence, human):
        """Separate admission for complete metadata evidence and human labels.

        No source date is copied into a planning time. This internal store API
        is not yet exposed to chat/HTTP; the host must collect explicit review.
        """
        from .reviewed_inputs import validate_human
        from .canvas_review import validate
        review_id = _identifier(review_id)
        if type(evidence) is not dict or type(human) is not dict:
            raise Rejected('Canvas review format')
        try:
            quote = evidence['fields']['/name']['value']
            source_id = evidence['citations']['/name']['source_id']
        except (KeyError, TypeError):
            raise Rejected('Canvas review format') from None
        if type(source_id) is not str or len(source_id) != 43 or not source_id.startswith('canvas:'):
            raise Rejected('Canvas review source')
        human = json.loads(_json(human))
        normalized = validate_human(quote, human)
        if normalized['role'] != 'assignment-due':
            raise Rejected('Canvas review assignment role required')
        with self.broker.ownership(), database(self.broker.task_path) as db:
            snapshot = self.broker._source_snapshot(db, source_id)
            key, context, actual_quote, citation = validate(snapshot, evidence)
            if actual_quote != quote:
                raise Rejected('Canvas review source mismatch')
            related = db.execute('SELECT * FROM reviewed_canvas_context WHERE assignment_key=?', (key,)).fetchone()
            marked = db.execute('SELECT id FROM reviewed_obligations WHERE canvas_key=?', (key,)).fetchone()
            if marked:
                review_id = marked['id']
                if related is None or related['review_id'] != review_id:
                    raise Rejected('Canvas review evidence missing')
            elif related:
                raise Rejected('Canvas review identity already used')
            old = db.execute('SELECT * FROM reviewed_obligations WHERE id=?', (review_id,)).fetchone()
            prior = db.execute('SELECT * FROM reviewed_canvas_context WHERE review_id=?', (review_id,)).fetchone()
            fields = (snapshot.source_id, snapshot.grant_id, snapshot.generation, snapshot.revision,
                      snapshot.sha256, snapshot.store_epoch, _json(citation), quote, _json(human), key)
            if old:
                if (old['forgotten'] or prior is None or prior['assignment_key'] != key
                        or old['projection_key'] is not None
                        or tuple(old[name] for name in ('source_id','grant_id','generation','revision',
                            'sha256','store_epoch','citation','quote','human','canvas_key')) != fields):
                    raise Rejected('Canvas review identity already used')
                self._current(db, old)
            else:
                if prior:
                    raise Rejected('Canvas review identity already used')
                db.execute('''INSERT INTO reviewed_obligations(id,source_id,grant_id,generation,revision,
                    sha256,store_epoch,citation,quote,human,canvas_key,forgotten)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,0)''', (review_id,) + fields)
                db.execute('INSERT INTO reviewed_canvas_context VALUES(?,?,?)', (review_id, key, context))
        return {'id':review_id, 'standing':'human-admitted-planning',
                'schedule_eligible':normalized['schedule_eligible'], 'authority':'proposal-only',
                'scope':'current local supplied-source store; no account partition', 'idempotent':bool(old)}

    def admit(self, review_id, citation, quote, human, projection=None):
        from .reviewed_inputs import validate_human
        review_id = _identifier(review_id)
        if type(human) is not dict:
            raise Rejected('review human format')
        human = json.loads(_json(human))
        # Caller data is bounded before a lock; it conveys no source authority.
        normalized = validate_human(quote, human)
        from .gmail_citation import _KEYS as message_keys
        if (type(citation) is not dict or set(citation) not in (_CITATION_KEYS,message_keys)
                or type(citation.get('source_id')) is not str):
            raise Rejected('review citation format')
        citation = dict(citation)
        with self.broker.ownership(), database(self.broker.task_path) as db:
            snapshot = self.broker._source_snapshot(db, citation['source_id'])
            validate_citation(snapshot, citation, quote)
            projection_key=projection_json=None
            if projection is not None:
                from .projection_review import validate
                projection_key,projection_json,_=validate(snapshot,projection,citation,quote)
                related=db.execute('SELECT review_id FROM reviewed_projection_context WHERE instance_key=?',(projection_key,)).fetchone()
                marked=db.execute('SELECT id FROM reviewed_obligations WHERE projection_key=?',(projection_key,)).fetchone()
                if marked:
                    review_id=marked['id']
                    if related is None:
                        raise Rejected('projection review evidence missing')
                    if related['review_id']!=review_id:
                        raise Rejected('projection review identity already used')
                elif related:
                    raise Rejected('projection review identity already used')
            old = db.execute('SELECT * FROM reviewed_obligations WHERE id=?', (review_id,)).fetchone()
            prior_context=db.execute('SELECT * FROM reviewed_projection_context WHERE review_id=?',(review_id,)).fetchone()
            if prior_context and projection_key!=prior_context['instance_key']:
                raise Rejected('projection review identity already used')
            if old and projection_key is not None and prior_context is None:
                raise Rejected('projection review identity already used')
            fields = (snapshot.source_id, snapshot.grant_id, snapshot.generation, snapshot.revision,
                      snapshot.sha256, snapshot.store_epoch, _json(citation), quote, _json(human),projection_key)
            if old:
                if old['forgotten'] or tuple(old[key] for key in (
                        'source_id','grant_id','generation','revision','sha256','store_epoch','citation','quote','human','projection_key')) != fields:
                    raise Rejected('review identity already used')
                # Idempotency may reuse only a currently readable evidence row.
                # Never report success over corrupt or missing stored context.
                self._current(db, old)
            else:
                db.execute('INSERT INTO reviewed_obligations(id,source_id,grant_id,generation,revision,sha256,store_epoch,citation,quote,human,projection_key,forgotten) VALUES(?,?,?,?,?,?,?,?,?,?,?,0)', (review_id,) + fields)
                if projection_key is not None:
                    db.execute('INSERT INTO reviewed_projection_context VALUES(?,?,?)',(review_id,projection_key,projection_json))
        return {'id': review_id, 'standing':'human-admitted-planning',
                'schedule_eligible':normalized['schedule_eligible'], 'authority':'proposal-only',
                'scope':'current local supplied-source store; no account partition', 'idempotent':bool(old)}

    def _current(self, db, row):
        snapshot = self.broker._source_snapshot(db, row['source_id'])
        if (row['store_epoch'] != snapshot.store_epoch or row['grant_id'] != snapshot.grant_id
                or row['generation'] != snapshot.generation or row['revision'] != snapshot.revision
                or row['sha256'] != snapshot.sha256):
            raise Rejected('review grant or epoch stale')
        if snapshot.revision == 'selected-canvas-assignment-v1' or snapshot.source_id.startswith('canvas:'):
            from .canvas_review import current as canvas_current
            return canvas_current(db, snapshot, row)
        if 'canvas_key' in row.keys():
            if row['canvas_key'] is not None or db.execute(
                    'SELECT 1 FROM reviewed_canvas_context WHERE review_id=?', (row['id'],)).fetchone():
                raise Rejected('Canvas review source mismatch')
        elif db.execute("SELECT 1 FROM sqlite_master WHERE name='reviewed_canvas_context'").fetchone():
            raise Rejected('Canvas review schema incomplete')
        try:citation=json.loads(row['citation'])
        except (ValueError,TypeError,RecursionError):
            raise Rejected('review citation corrupt') from None
        validate_citation(snapshot, citation, row['quote'])
        if 'projection_key' not in row.keys():
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='reviewed_projection_context'").fetchone():
                raise Rejected('projection review schema incomplete')
            return None  # This row predates projection admissions.
        from .projection_review import current
        return current(db,snapshot,row)

    def read(self, ids, *, deadline_comparison_secret=None):
        from .reviewed_inputs import validate_human
        if type(ids) is not list or len(ids) > 100 or len(set(_identifier(x) for x in ids)) != len(ids):
            raise Rejected('review identities')
        rows, omitted = [], []
        with self.broker.ownership(), database(self.broker.task_path) as db:
            self.broker._require_current(db)
            for identifier in ids:
                row = db.execute('SELECT * FROM reviewed_obligations WHERE id=?', (identifier,)).fetchone()
                if row is None or row['forgotten']:
                    omitted.append({'id':identifier,'reason':'unavailable'})
                    continue
                try:
                    projection=self._current(db, row)
                    human = json.loads(row['human'])
                    normalized = validate_human(row['quote'], human)
                    resolution = (self._response_resolution(db,row)
                                  if normalized['role'] == 'response-awaited' else None)
                    if (projection is not None and projection.get('kind') == 'canvas-human-planning-v1'
                            and normalized['role'] != 'assignment-due'):
                        raise Rejected('Canvas review assignment role required')
                except (Rejected,ValueError,TypeError,RecursionError):
                    omitted.append({'id':identifier,'reason':'source-or-grant-stale'})
                    continue
                rows.append({'id':identifier, 'quote':row['quote'], 'citation':json.loads(row['citation']),
                             'human':human, 'normalized':normalized, 'standing':'human-admitted-planning'})
                if normalized['role'] == 'response-awaited':
                    rows[-1]['response_store_epoch'] = row['store_epoch']
                    if resolution is not None:
                        rows[-1]['response_resolution'] = resolution
                    elif normalized['applicability']=='applicable' and normalized['state'] in ('open','blocked'):
                        reminder = self._followup(db,row)
                        if reminder is not None:
                            rows[-1]['followup_reminder'] = reminder
                if deadline_comparison_secret is not None and normalized['work_key']:
                    # Match only explicit labels on the same grant, evidence and role.
                    identity = _json([row['store_epoch'], row['grant_id'], row['citation'],
                                      normalized['role'], normalized['work_key']])
                    rows[-1]['comparison_key'] = hmac.new(deadline_comparison_secret, identity.encode('utf-8'), 'sha256').hexdigest()
                if projection is not None:
                    key = 'canvas' if projection.get('kind') == 'canvas-human-planning-v1' else 'projection'
                    rows[-1][key]=projection
        return {'rows':rows,'omitted':omitted,'authority':'proposal-only',
                'scope':'current local supplied-source store; no account partition'}

    def planning_inputs(self, ids, *, deadline_comparison_secret=None):
        from .reviewed_inputs import planning_record
        from .planning_time import parse_instant
        result = self.read(ids, deadline_comparison_secret=deadline_comparison_secret)
        # Explicit caller keys link rows; similar titles never merge sources.
        conflicts, blocked = [], set()
        related = {}
        for row in result['rows']:
            key = row['normalized']['work_key']
            if key:
                related.setdefault(key, []).append({'id':row['id'], 'role':row['normalized']['role']})
        for index, left in enumerate(result['rows']):
            a = left['normalized']
            if not a['work_key']:
                continue
            for right in result['rows'][index+1:]:
                b = right['normalized']
                if a['work_key'] == b['work_key'] and a['role'] == b['role']:
                    times = lambda row: tuple(parse_instant(row[k], None) if row[k] is not None else None
                                              for k in ('start','end','earliest','deadline'))
                    different = a['time_form'] == b['time_form'] == 'instant' and times(a) != times(b)
                    different_dates = a['time_form'] == b['time_form'] == 'date' and a['date'] != b['date']
                    conflicts.append({'ids':[left['id'],right['id']], 'reason':
                        'different-human-times' if different else 'different-human-dates' if different_dates else 'related-records-require-selection'})
                    blocked.update((left['id'],right['id']))
        hard, work = [], []
        for row in result['rows']:
            if row['id'] in blocked:
                continue
            try:
                converted = planning_record(row['id'], row['normalized'])
            except Exception:
                if self.read(ids, deadline_comparison_secret=deadline_comparison_secret) != result:
                    raise Rejected('review inputs changed during planning') from None
                raise
            hard.extend(converted['hard']); work.extend(converted['work'])
        if self.read(ids, deadline_comparison_secret=deadline_comparison_secret) != result:
            raise Rejected('review inputs changed during planning')
        return dict(result, hard=hard, work=work, conflicts=conflicts,
                    relations=[{'key':key,'members':members,
                        'authority':'explicit human relation only; distinct roles and source claims retained'}
                        for key,members in related.items() if len(members)>1],
                    evidence_status='human planning labels; quotes and applicability are not semantic proof')

    def deadline_view(self, ids, days, start, end, *, comparison_secret=None):
        """Project only current, applicable reviewed deadlines, without allocating work."""
        from .planning_time import parse_instant
        inputs = self.planning_inputs(ids, deadline_comparison_secret=comparison_secret)
        candidates = []
        roles = {'assignment-due','registration-deadline','reply-needed','action-request'}
        for row in inputs['rows']:
            h = row['normalized']
            if h['role'] not in roles or h['applicability'] != 'applicable' or h['state'] not in ('open','blocked'):
                continue
            if h['time_form'] == 'date':
                if h['date'] not in days:
                    continue
            elif h['time_form'] == 'instant' and h['deadline'] is not None:
                if not start <= parse_instant(h['deadline'],None) < end:
                    continue
            else:
                continue
            keys = ('title','role','applicability','state','time_form','date','signup','deadline')
            candidate = dict(id=row['id'],citation=row['citation'],standing=row['standing'],
                human={key:row['human'][key] for key in keys},normalized={key:h[key] for key in keys})
            if 'comparison_key' in row:
                candidate['comparison_key'] = row['comparison_key']
            candidates.append(candidate)
        selected = {row['id'] for row in candidates}
        conflicts = [pair for pair in inputs['conflicts'] if selected.intersection(pair['ids'])]
        withheld = {identifier for pair in conflicts for identifier in pair['ids']}
        result = dict(coverage='reviewed-deadlines',rows=[row for row in candidates if row['id'] not in withheld],
                      omitted_count=len(inputs['omitted']),conflicts_count=len(conflicts),authority='proposal-only',effects=[])
        if withheld:
            result['conflicting_items'] = [
                dict(id=row['id'], title=row['human']['title'], role=row['human']['role'], citation=row['citation'])
                for row in candidates if row['id'] in withheld
            ]
        return result

    @staticmethod
    def _response_resolution(db, row):
        exists = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='reviewed_response_resolutions'").fetchone()
        if not exists:
            return None
        resolved = db.execute('SELECT source_sha256,generation,store_epoch,resolved_at FROM reviewed_response_resolutions WHERE review_id=?',
                              (row['id'],)).fetchone()
        if resolved is None:
            return None
        if tuple(resolved[key] for key in ('source_sha256','generation','store_epoch')) != (
                row['sha256'],row['generation'],row['store_epoch']):
            raise Rejected('review response resolution mismatch')
        _resolution_timestamp(resolved['resolved_at'])
        return {'status':'resolved-by-user', 'resolved_at':resolved['resolved_at']}

    def resolve_response(self, review_id, source_sha256, generation, store_epoch, *, human_confirmed):
        from .reviewed_inputs import validate_human
        review_id = _identifier(review_id)
        store_epoch = _identifier(store_epoch)
        if (human_confirmed is not True or type(generation) is not int or generation<1 or
                type(source_sha256) is not str or len(source_sha256)!=64 or
                any(ch not in '0123456789abcdef' for ch in source_sha256)):
            raise Rejected('review response confirmation')
        with self.broker.ownership(), database(self.broker.task_path) as db:
            self.broker._require_current(db)
            row = db.execute('SELECT * FROM reviewed_obligations WHERE id=?',(review_id,)).fetchone()
            if (row is None or row['forgotten'] or row['sha256']!=source_sha256 or
                    row['generation']!=generation or row['store_epoch']!=store_epoch):
                raise Rejected('review response unavailable')
            self._current(db, row)
            human = validate_human(row['quote'],json.loads(row['human']))
            if human['role']!='response-awaited' or human['state'] not in ('open','blocked'):
                raise Rejected('review response role')
            db.execute('''CREATE TABLE IF NOT EXISTS reviewed_response_resolutions(
                review_id TEXT PRIMARY KEY, source_sha256 TEXT NOT NULL, generation INTEGER NOT NULL,
                store_epoch TEXT NOT NULL, resolved_at TEXT NOT NULL)''')
            saved = self._response_resolution(db, row)
            if saved is None:
                resolved_at = datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z')
                db.execute('INSERT INTO reviewed_response_resolutions VALUES(?,?,?,?,?)',
                           (review_id,source_sha256,generation,row['store_epoch'],resolved_at))
                saved = {'status':'resolved-by-user','resolved_at':resolved_at}
            self._delete_followup(db,review_id)
        return {'id':review_id, **saved, 'effects':[]}

    @staticmethod
    def _followup_table(db):
        return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='reviewed_followups'").fetchone()

    @staticmethod
    def _followup_date(day, zone):
        from .planning_time import TimeFault, _zone
        try:
            if type(day) is not str or len(day)!=10 or date.fromisoformat(day).isoformat()!=day:
                raise ValueError()
            _zone(zone)
        except (TypeError, ValueError, TimeFault):
            raise Rejected('review follow-up date') from None

    @classmethod
    def _followup(cls, db, row):
        if not cls._followup_table(db):
            return None
        saved = db.execute('SELECT * FROM reviewed_followups WHERE review_id=?',(row['id'],)).fetchone()
        if saved is None or (saved['source_sha256'],saved['generation'],saved['store_epoch']) != (
                row['sha256'],row['generation'],row['store_epoch']):
            return None
        try:
            cls._followup_date(saved['day'],saved['zone'])
        except Rejected:
            return None
        return {'day':saved['day'],'zone':saved['zone']}

    @classmethod
    def _delete_followup(cls, db, review_id):
        if cls._followup_table(db):
            db.execute('DELETE FROM reviewed_followups WHERE review_id=?',(review_id,))

    def set_followup(self, review_id, source_sha256, generation, store_epoch, day, zone, *, human_confirmed):
        from .reviewed_inputs import validate_human
        review_id = _identifier(review_id)
        store_epoch = _identifier(store_epoch)
        if human_confirmed is not True or type(generation) is not int or generation<1:
            raise Rejected('review follow-up confirmation')
        self._followup_date(day,zone)
        with self.broker.ownership(), database(self.broker.task_path) as db:
            self.broker._require_current(db)
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='reviewed_obligations'").fetchone():
                raise Rejected('review follow-up unavailable')
            row = db.execute('SELECT * FROM reviewed_obligations WHERE id=?',(review_id,)).fetchone()
            if (row is None or row['forgotten'] or row['sha256']!=source_sha256 or
                    row['generation']!=generation or row['store_epoch']!=store_epoch):
                raise Rejected('review follow-up unavailable')
            self._current(db,row)
            human = validate_human(row['quote'],json.loads(row['human']))
            if (human['role']!='response-awaited' or human['applicability']!='applicable' or
                    human['state'] not in ('open','blocked') or self._response_resolution(db,row) is not None):
                raise Rejected('review follow-up unavailable')
            db.execute("""CREATE TABLE IF NOT EXISTS reviewed_followups(
                review_id TEXT PRIMARY KEY, source_sha256 TEXT NOT NULL, generation INTEGER NOT NULL,
                store_epoch TEXT NOT NULL, day TEXT NOT NULL, zone TEXT NOT NULL)""")
            db.execute("""INSERT INTO reviewed_followups VALUES(?,?,?,?,?,?)
                ON CONFLICT(review_id) DO UPDATE SET source_sha256=excluded.source_sha256,
                generation=excluded.generation,store_epoch=excluded.store_epoch,day=excluded.day,zone=excluded.zone""",
                       (review_id,source_sha256,generation,store_epoch,day,zone))
        return {'id':review_id,'status':'followup-saved','day':day,'zone':zone,'effects':[]}

    def remove_followup(self, review_id, source_sha256, generation, store_epoch, *, human_confirmed):
        review_id = _identifier(review_id)
        store_epoch = _identifier(store_epoch)
        if human_confirmed is not True or type(generation) is not int or generation<1:
            raise Rejected('review follow-up confirmation')
        with self.broker.ownership(), database(self.broker.task_path) as db:
            self.broker._require_current(db)
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='reviewed_obligations'").fetchone():
                raise Rejected('review follow-up unavailable')
            row = db.execute('SELECT sha256,generation,store_epoch FROM reviewed_obligations WHERE id=?',
                             (review_id,)).fetchone()
            if row is None or tuple(row) != (source_sha256,generation,store_epoch):
                raise Rejected('review follow-up unavailable')
            if self._followup_table(db):
                db.execute("""DELETE FROM reviewed_followups WHERE review_id=? AND source_sha256=?
                    AND generation=? AND store_epoch=?""",(review_id,source_sha256,generation,store_epoch))
        return {'id':review_id,'status':'followup-removed','effects':[]}

    def _decision_source(self, db, review_id, source_sha256, generation, store_epoch=None):
        from .reviewed_inputs import validate_human
        if type(generation) is not int or generation<1 or type(source_sha256) is not str:
            raise Rejected('review decision source')
        row=db.execute('SELECT * FROM reviewed_obligations WHERE id=?',(_identifier(review_id),)).fetchone()
        if (row is None or row['forgotten'] or row['sha256']!=source_sha256 or row['generation']!=generation or
                store_epoch is not None and row['store_epoch']!=store_epoch):
            raise Rejected('review decision source unavailable')
        self._current(db,row)
        human=validate_human(row['quote'],json.loads(row['human']))
        return row,human

    def prepare_decision(self, review_id, source_sha256, generation):
        with self.broker.ownership(), database(self.broker.task_path) as db:
            self.broker._require_current(db)
            row,_=self._decision_source(db,review_id,source_sha256,generation)
            return dict(status='review-decision-ready',id=review_id,source_sha256=source_sha256,
                        generation=generation,store_epoch=row['store_epoch'],effects=[])

    def decision_candidates(self, review_id, source_sha256, generation, store_epoch):
        candidates=[]
        epoch=_identifier(store_epoch)
        with self.broker.ownership(), database(self.broker.task_path) as db:
            self.broker._require_current(db)
            self._decision_source(db,review_id,source_sha256,generation,epoch)
            rows=db.execute('SELECT id,sha256,generation FROM reviewed_obligations WHERE id<>? AND forgotten=0 ORDER BY rowid DESC LIMIT 101',
                            (review_id,)).fetchall()
            for candidate in rows[:100]:
                try:
                    _,human=self._decision_source(db,candidate['id'],candidate['sha256'],candidate['generation'],epoch)
                except (ValueError,TypeError,RecursionError,Rejected):
                    continue
                candidates.append(dict(id=candidate['id'],source_sha256=candidate['sha256'],
                                       generation=candidate['generation'],title=human['title'],role=human['role']))
        return dict(status='review-decision-candidates',entries=candidates,truncated=len(rows)>100,effects=[])

    def _decision_support(self,db,value,review_id,epoch):
        support=value.get('support')
        if support is None:
            return None
        if support['id']==review_id:
            raise Rejected('review decision support duplicates primary source')
        record,human=self._decision_source(db,support['id'],support['source_sha256'],support['generation'],epoch)
        return dict(id=record['id'],title=human['title'],role=human['role'],citation=json.loads(record['citation']))

    def save_decision(self, review_id, source_sha256, generation, store_epoch, value, *,
                      human_confirmed, supersedes=None):
        if human_confirmed is not True:
            raise Rejected('review decision confirmation')
        encoded=_decision_fields(value)
        epoch=_identifier(store_epoch)
        if supersedes is not None:
            _identifier(supersedes)
        with self.broker.ownership(), database(self.broker.task_path) as db:
            self.broker._require_current(db)
            self._decision_source(db,review_id,source_sha256,generation,epoch)
            self._decision_support(db,value,review_id,epoch)
            db.execute('''CREATE TABLE IF NOT EXISTS reviewed_decisions(
                id TEXT PRIMARY KEY, review_id TEXT NOT NULL, source_sha256 TEXT NOT NULL,
                generation INTEGER NOT NULL, store_epoch TEXT NOT NULL, value TEXT NOT NULL,
                forgotten INTEGER NOT NULL DEFAULT 0, supersedes TEXT)''')
            columns={column[1] for column in db.execute('PRAGMA table_info(reviewed_decisions)')}
            if 'supersedes' not in columns:
                db.execute('ALTER TABLE reviewed_decisions ADD COLUMN supersedes TEXT')
            db.execute('CREATE UNIQUE INDEX IF NOT EXISTS reviewed_decisions_one_revision ON reviewed_decisions(supersedes)')
            identity=_decision_id(epoch,review_id,encoded,supersedes)
            existing=db.execute('SELECT * FROM reviewed_decisions WHERE id=?',(identity,)).fetchone()
            if supersedes is not None:
                previous=db.execute('SELECT * FROM reviewed_decisions WHERE id=?',(supersedes,)).fetchone()
                newer=db.execute('SELECT id FROM reviewed_decisions WHERE supersedes=?',(supersedes,)).fetchone()
                if (previous is None or previous['forgotten'] or previous['review_id']!=review_id or
                        previous['source_sha256']!=source_sha256 or previous['generation']!=generation or
                        previous['store_epoch']!=epoch or previous['value']==encoded or
                        newer is not None and newer['id']!=identity):
                    raise Rejected('review decision revision unavailable')
            if existing is not None:
                if existing['forgotten'] or tuple(existing[key] for key in (
                        'review_id','source_sha256','generation','store_epoch','value','supersedes'))!=(
                            review_id,source_sha256,generation,epoch,encoded,supersedes):
                    raise Rejected('review decision unavailable')
            else:
                if db.execute('SELECT count(*) FROM reviewed_decisions').fetchone()[0]>=100:
                    raise Rejected('review decision limit')
                db.execute('INSERT INTO reviewed_decisions VALUES(?,?,?,?,?,?,0,?)',
                           (identity,review_id,source_sha256,generation,epoch,encoded,supersedes))
        receipt=dict(status='review-decision-saved',id=identity,review_id=review_id,store_epoch=epoch,effects=[])
        if supersedes is not None:
            receipt['supersedes']=supersedes
        return receipt

    def list_decisions(self):
        entries=[]
        omitted=0
        with self.broker.ownership(), database(self.broker.task_path) as db:
            self.broker._require_current(db)
            exists=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='reviewed_decisions'").fetchone()
            rows=db.execute('SELECT * FROM reviewed_decisions WHERE forgotten=0 ORDER BY rowid DESC LIMIT 101').fetchall() if exists else []
            has_lineage=exists and any(column[1]=='supersedes' for column in db.execute('PRAGMA table_info(reviewed_decisions)'))
            replaced={row[0] for row in db.execute('SELECT supersedes FROM reviewed_decisions WHERE supersedes IS NOT NULL')} if has_lineage else set()
            for record in rows[:100]:
                try:
                    review,human=self._decision_source(db,record['review_id'],record['source_sha256'],
                                                       record['generation'],record['store_epoch'])
                    value=json.loads(record['value'])
                    prior=record['supersedes'] if has_lineage else None
                    if (_decision_fields(value)!=record['value'] or
                            _decision_id(record['store_epoch'],record['review_id'],record['value'],prior)!=record['id']):
                        raise Rejected('review decision record mismatch')
                    support=self._decision_support(db,value,record['review_id'],record['store_epoch'])
                except (ValueError,TypeError,RecursionError,Rejected):
                    omitted+=1
                    continue
                entries.append(dict(id=record['id'],store_epoch=record['store_epoch'],decision=value,
                                    supersedes=prior,superseded=record['id'] in replaced,alternative=False,
                                    source=dict(id=review['id'],title=human['title'],role=human['role'],
                                                citation=json.loads(review['citation']))))
                if support is not None:
                    entries[-1]['support_source']=support
        choices={}
        for entry in entries:
            if not entry['superseded']:
                value=entry['decision']
                key=(entry['source']['id'],value['title'],value['date'])
                choices.setdefault(key,set()).add(value['options'][value['selected']])
        for entry in entries:
            value=entry['decision']
            key=(entry['source']['id'],value['title'],value['date'])
            entry['alternative']=not entry['superseded'] and len(choices.get(key,()))>1
        return dict(status='review-decisions',entries=entries,unavailable=omitted,
                    truncated=len(rows)>100,effects=[])

    def forget_decision(self, identity, store_epoch, *, human_confirmed):
        identity,epoch=_identifier(identity),_identifier(store_epoch)
        if human_confirmed is not True:
            raise Rejected('review decision confirmation')
        with self.broker.ownership(), database(self.broker.task_path) as db:
            self.broker._require_current(db)
            current=db.execute("SELECT value FROM meta WHERE key='epoch'").fetchone()[0]
            exists=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='reviewed_decisions'").fetchone()
            if not exists or current!=epoch or db.execute(
                    'UPDATE reviewed_decisions SET forgotten=1 WHERE id=? AND store_epoch=?',(identity,epoch)).rowcount!=1:
                raise Rejected('review decision unavailable')
        return dict(status='review-decision-forgotten',id=identity,purge='not-run',effects=[])

    def forget(self, review_id):
        review_id = _identifier(review_id)
        with self.broker.ownership(), database(self.broker.task_path) as db:
            self.broker._require_current(db)
            db.execute('UPDATE reviewed_obligations SET forgotten=1 WHERE id=?', (review_id,))
            self._delete_followup(db,review_id)
        return {'id':review_id,'retrieval':'excluded','purge':'not-run'}

    @staticmethod
    def _for_day(inputs, day, start, end):
        """Keep overlapping timed items and unresolved items relevant to the selected day."""
        hard = [row for row in inputs['hard'] if row['start'] < end and row['end'] > start]
        work = [row for row in inputs['work'] if row['earliest'] < end and
                (row['deadline'] is None or row['deadline'] > start)]
        from .planning_time import parse_instant
        relevant = set()
        for row in inputs['rows']:
            human = row['normalized']
            if human['time_form'] == 'unresolved':
                relevant.add(row['id'])
            elif human['time_form'] == 'date':
                if human['date'] == day:
                    relevant.add(row['id'])
            else:
                first = human['start'] or human['earliest']
                last = human['end'] or human['deadline']
                if parse_instant(first, None) < end and (last is None or parse_instant(last, None) > start):
                    relevant.add(row['id'])
        # Related claims were withheld before filtering. Show both claims when
        # one is relevant, without turning the selected date into a resolution.
        conflicts = [conflict for conflict in inputs['conflicts'] if relevant.intersection(conflict['ids'])]
        for conflict in conflicts:
            relevant.update(conflict['ids'])
        relations = [group for group in inputs['relations']
                     if any(member['id'] in relevant for member in group['members'])]
        for group in relations:
            relevant.update(member['id'] for member in group['members'])
        return dict(inputs, hard=hard, work=work, relations=relations, conflicts=conflicts,
                    rows=[row for row in inputs['rows'] if row['id'] in relevant])

    def propose(self, ids, now, until, work_exclusion=None, *, fixed_buffer_minutes=None,
                selected_day=None, compare_exclusion=False, focus_break=None, work_estimate=None, following_date=None):
        from .planning_time import parse_instant
        from .day_plan import propose_day
        if type(ids) is list and not ids:
            raise Rejected('review proposal requires selected rows')
        start, finish = parse_instant(now, None), parse_instant(until, None)
        inputs = self.planning_inputs(ids)
        baseline = {key:inputs[key] for key in ('rows','omitted','authority','scope')}
        prior_ends = ()
        if following_date is not None:
            if selected_day is None or any(value is not None for value in
                    (work_exclusion,fixed_buffer_minutes,focus_break,work_estimate)):
                raise Rejected('two dates require the standard proposal')
            following_start = parse_instant(following_date['start'], None)
            following_end = parse_instant(following_date['end'], None)
            if finish != following_start:
                raise Rejected('planning dates must be adjacent')
            first = self._for_day(inputs, selected_day, start, finish)
            second = self._for_day(inputs, following_date['day'], following_start, following_end)
            def combine(key, identity):
                return list({identity(row):row for part in (first,second) for row in part[key]}.values())
            inputs = dict(inputs,
                hard=combine('hard',lambda row:row['id']), work=combine('work',lambda row:row['id']),
                rows=combine('rows',lambda row:row['id']), relations=combine('relations',lambda row:row['key']),
                conflicts=combine('conflicts',lambda row:tuple(row['ids'])))
        elif selected_day is not None:
            from datetime import timedelta
            transition = focus_break.get('transition') if type(focus_break) is dict else fixed_buffer_minutes
            if type(transition) is int and 1 <= transition <= 60:
                duration = timedelta(minutes=transition)
                prior_ends = tuple(row['end'] for row in inputs['hard']
                                   if row['end'] <= start and start-row['end'] < duration)
            inputs = self._for_day(inputs, selected_day, start, finish)
        prior = {'prior_ends':prior_ends} if prior_ends else {}
        try:
            if following_date is not None:
                from .day_plan import propose_two_day_span
                proposal = propose_two_day_span(start,finish,following_end,inputs['hard'],inputs['work'])
            elif work_estimate is not None:
                if work_exclusion is not None or fixed_buffer_minutes is not None or focus_break is not None:
                    raise Rejected('choose one flexible-work constraint')
                from .day_plan import compare_work_placement, work_minutes_for
                expected = validate_work_estimate(work_estimate)
                identifier = expected['id']
                row = next((row for row in inputs['rows'] if row['id']==identifier),None)
                selected = next((item for item in inputs['work'] if item['id']==identifier),None)
                if (row is None or selected is None or selected['state']!='open' or
                        selected['minutes']!=expected['expected_minutes'] or
                        row['citation'].get('resource_sha256',row['citation'].get('sha256'))!=expected['source_sha256'] or
                        row['citation']['grant_generation']!=expected['generation']):
                    raise Rejected('work estimate no longer matches the reviewed input')
                standard=propose_day(start,finish,inputs['hard'],inputs['work'])
                adjusted=[dict(item,minutes=expected['minutes']) if item['id']==identifier else item for item in inputs['work']]
                proposal=propose_day(start,finish,inputs['hard'],adjusted)
                impact=compare_work_placement(standard,proposal)
                proposal['work_estimate']={**expected,
                    'previous_placed':work_minutes_for(standard,identifier),
                    'proposed_placed':work_minutes_for(proposal,identifier)}
                proposal['work_estimate_impact']=impact
            elif focus_break is not None:
                if work_exclusion is not None or fixed_buffer_minutes is not None:
                    raise Rejected('choose one flexible-work constraint')
                from .day_plan import propose_day_with_focus_break
                proposal = propose_day_with_focus_break(start,finish,inputs['hard'],inputs['work'],focus_break,**prior)
            elif fixed_buffer_minutes is not None:
                if work_exclusion is not None:
                    raise Rejected('choose one flexible-work constraint')
                from .day_plan import propose_day_with_fixed_buffer
                proposal = propose_day_with_fixed_buffer(start, finish, inputs['hard'], inputs['work'],
                                                         fixed_buffer_minutes,**prior)
            elif work_exclusion is None:
                proposal = propose_day(start, finish, inputs['hard'], inputs['work'])
            else:
                from .day_plan import propose_day_with_exclusion
                proposal = propose_day_with_exclusion(start, finish, inputs['hard'], inputs['work'], work_exclusion)
                if compare_exclusion:
                    from .day_plan import compare_work_placement
                    standard = propose_day(start, finish, inputs['hard'], inputs['work'])
                    proposal['exclusion_impact'] = compare_work_placement(standard,proposal)
        except Exception:
            if self.read(ids) != baseline:
                raise Rejected('review inputs changed during proposal') from None
            raise
        if self.read(ids) != baseline:
            raise Rejected('review inputs changed during proposal')
        unresolved = [row['id'] for row in inputs['rows'] if not row['normalized']['schedule_eligible']]
        return {'proposal':proposal, 'rows':inputs['rows'], 'omitted':inputs['omitted'],
                'conflicts':inputs['conflicts'], 'ineligible':unresolved,
                'relations':inputs['relations'],
                'feasible_for_selected_reviewed_inputs': bool(proposal['all_placed'] and not proposal['hard_conflicts']
                    and not inputs['conflicts'] and not inputs['omitted'] and not unresolved),
                'authority':'proposal-only', 'scope':inputs['scope'],
                'coverage':'selected human-reviewed rows only; not a complete personal schedule',
                'effects':[]}
