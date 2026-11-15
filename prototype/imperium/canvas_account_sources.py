"""Scoped Canvas fetch/admission under one broker; no application/account setup.

Default disabled. Consent flags and configured account ID are caller assertions,
not authenticated human/account identity. No credential persistence/discovery.
Real setup must bind the credential provider to the consented institution/account.
Read/storage grant expires in300 SQLite UTC seconds. Expiry/revoke exclude access,
not physical retention; already dispatched requests/returned references remain.
"""
from datetime import date, datetime
import hashlib
import json
import re
import secrets
import threading
import time
import uuid

from .broker import Rejected, database
from .canvas_read import CanvasReadClient, CanvasReadPage, _origin, _path
from .canvas_assignment import _identity
from .canvas_instructors import _load, _id
from .canvas_read_process import _pairs

PROFILE='canvas-api-response-v1'
_EVENT=type(threading.Event())
_META={'profile','source_id','sha256','origin','account_id','parent_grant',
       'parent_generation','operation','request_path','acquired_at','account_identity','store_epoch'}


def _json(text):
    if type(text) is not str or len(text)>8192:
        raise Rejected('canvas source metadata refused')
    return json.loads(text,object_pairs_hook=_pairs)


def _scope(db,grant_id,generation,epoch=None):
    row=db.execute('SELECT p.*,g.generation,g.active,g.capability FROM canvas_api_permits p '
        'JOIN grants g ON g.id=p.grant_id WHERE p.grant_id=?',(grant_id,)).fetchone()
    now=db.execute("SELECT CAST(strftime('%s','now') AS INTEGER)").fetchone()[0]
    current_epoch=db.execute("SELECT value FROM meta WHERE key='epoch'").fetchone()[0]
    recovery=db.execute("SELECT value FROM meta WHERE key='recovery_required'").fetchone()[0]
    if (row is None or row['capability']!='canvas-api-read' or row['active']!=1
            or type(generation) is not int or row['generation']!=generation
            or type(row['expires']) is not int or row['expires']<=now or recovery!='0'
            or row['store_epoch']!=current_epoch or (epoch is not None and epoch!=current_epoch)):
        raise Rejected('canvas read grant unavailable')
    return row,now


def validate_api_source(db,source):
    """Broker-owned pure DB check; no component callbacks or nested ownership."""
    failed=False
    try:
        record=db.execute('SELECT metadata FROM source_acquisitions WHERE source_id=?',(source['id'],)).fetchone()
        meta=_json(record[0]) if record is not None else None
        identity=source['id'][len('canvas-api:'):]
        if (type(meta) is not dict or set(meta)!=_META or not source['id'].startswith('canvas-api:')
                or str(uuid.UUID(identity))!=identity or source['revision']!=PROFILE
                or source['grant_id']!='canvas-api-source:'+identity
                or meta['profile']!=PROFILE or meta['source_id']!=source['id']
                or meta['sha256']!=source['sha256'] or meta['account_identity']!='configured-unverified'
                or type(meta['acquired_at']) is not int):
            raise ValueError('metadata')
        row,now=_scope(db,meta['parent_grant'],meta['parent_generation'],meta['store_epoch'])
        _origin(row['origin'])
        if _identity(row['account_id'])[0]!=row['account_id']:raise ValueError('account')
        if (meta['origin']!=row['origin'] or meta['account_id']!=row['account_id']
                or {'operation':meta['operation'],'path':meta['request_path']} not in _json(row['requests'])
                or not 0<=meta['acquired_at']<=now):
            raise ValueError('metadata')
    except Exception:
        failed=True
    if failed:
        raise Rejected('canvas source provenance unavailable')


class CanvasAccountSources:
    def __init__(self,broker,origin,account_id,credential,*,_client=CanvasReadClient):
        self.broker=broker
        self._origin=_origin(origin)
        self._account_id=_identity(account_id)[0]
        if not callable(credential) or not callable(_client):
            raise Rejected('canvas configuration refused')
        self._credential,self._client=credential,_client
        self._lock=threading.RLock()
        self._grant='canvas-api-read:'+str(uuid.uuid4())
        self._generation,self._epoch=0,None
        self._active,self._closed,self._reads=False,False,{}

    @property
    def origin(self):return self._origin

    @property
    def account_id(self):return self._account_id

    def snapshot(self):
        with self._lock,self.broker.ownership(),database(self.broker.task_path) as db:
            row=db.execute('SELECT generation,active FROM grants WHERE id=?',(self._grant,)).fetchone()
            generation=row['generation'] if row else 0
            allowed=False
            try:
                _scope(db,self._grant,generation,self._epoch)
                allowed=self._active and not self._closed and generation==self._generation
            except Rejected:
                pass
            return dict(origin=self.origin,account_id=self.account_id,generation=generation,
                phase='active' if allowed else 'disabled',authority='local configured-account consent only')

    def issue(self,requests,*,expected_generation,human_confirmed,allow_read,allow_storage):
        if (human_confirmed is not True or allow_read is not True or allow_storage is not True
                or type(expected_generation) is not int or expected_generation<0
                or type(requests) is not list or not 1<=len(requests)<=32):
            raise Rejected('canvas consent refused')
        scope=[]
        for request in requests:
            if (type(request) is not dict or set(request)!={'operation','course_id'}
                    or request['operation']=='course-assignments'):
                # Assignment discovery is transient and has its own admitted provider route.
                raise Rejected('canvas scope refused')
            value={'operation':request['operation'],'path':_path(request['operation'],request['course_id'])}
            if value in scope:raise Rejected('canvas duplicate scope')
            scope.append(value)
        with self._lock:
            if self._closed:raise Rejected('canvas session closed')
            with self.broker.ownership(),database(self.broker.task_path) as db:
                self.broker._require_current(db)
                row=db.execute('SELECT generation FROM grants WHERE id=?',(self._grant,)).fetchone()
                old=row[0] if row else 0
                if old!=expected_generation or old>=2**63-1:raise Rejected('canvas consent stale')
                generation=old+1
                epoch=db.execute("SELECT value FROM meta WHERE key='epoch'").fetchone()[0]
                db.execute('INSERT OR REPLACE INTO grants VALUES(?,?,1,?)',(self._grant,generation,'canvas-api-read'))
                db.execute("INSERT OR REPLACE INTO canvas_api_permits VALUES(?,?,?,?,CAST(strftime('%s','now') AS INTEGER)+300,?)",
                    (self._grant,self.origin,self.account_id,json.dumps(scope),epoch))
            for event,client in self._reads.values():event.set()
            self._generation,self._epoch,self._active=generation,epoch,True
        return self.snapshot()

    def revoke(self):
        with self._lock:
            self._active=False
            for event,client in self._reads.values():event.set()
            with self.broker.ownership(),database(self.broker.task_path) as db:
                db.execute('UPDATE grants SET active=0,generation=generation+1 WHERE id=? AND active=1',(self._grant,))
        return self.snapshot()

    def close(self):
        try:return self.revoke()
        finally:
            with self._lock:self._closed=True

    def _allowed(self,ticket,generation,origin,operation,path):
        with self._lock:
            slot=self._reads.get(ticket)
            if (self._closed or not self._active or slot is None or slot[0].is_set()
                    or generation!=self._generation or origin!=self.origin):return False
            try:
                with self.broker.ownership(),database(self.broker.task_path) as db:
                    row,_=_scope(db,self._grant,generation,self._epoch)
                    return (row['origin']==self.origin and row['account_id']==self.account_id
                            and {'operation':operation,'path':path} in _json(row['requests']))
            except Exception:
                slot[0].set()
                return False

    def read(self,operation,course_id=None,*,cancel):
        if type(cancel) is not _EVENT:raise Rejected('canvas cancel event refused')
        path=_path(operation,course_id)
        ticket=str(uuid.uuid4());client=None;failed=False;receipt=None
        with self._lock:
            if (self._closed or not self._active or cancel.is_set() or len(self._reads)>=2
                    or any(event is cancel for event,client in self._reads.values())):
                raise Rejected('canvas read unavailable')
            generation=self._generation
            self._reads[ticket]=(cancel,None)
        try:
            def current(origin,op,request_path):
                return (op==operation and request_path==path
                        and self._allowed(ticket,generation,origin,op,request_path))
            def credential(origin):
                if not current(origin,operation,path):raise Rejected('canvas credential denied')
                return self._credential(origin,self.account_id)
            if not current(self.origin,operation,path):raise Rejected('canvas read unavailable')
            client=self._client(self.origin,current,credential)
            with self._lock:
                if self._closed or not self._active or generation!=self._generation or cancel.is_set():
                    raise Rejected('canvas read stale')
                self._reads[ticket]=(cancel,client)
            page=client.read(operation,course_id,cancel=cancel)
            if (type(page) is not CanvasReadPage or page.origin!=self.origin or page.operation!=operation
                    or page.request_path!=path or type(page.content) is not bytes):
                raise Rejected('canvas response refused')
            resource=_load(page.content,dict if operation=='course' else list)
            if operation=='course' and _id(resource,'id')!=_identity(course_id)[0]:
                raise Rejected('canvas response course mismatch')
            with self._lock,self.broker.ownership(),database(self.broker.task_path) as db:
                if (self._closed or not self._active or cancel.is_set() or generation!=self._generation):
                    raise Rejected('canvas read stale')
                permit,now=_scope(db,self._grant,generation,self._epoch)
                if (permit['origin']!=self.origin or permit['account_id']!=self.account_id
                        or {'operation':operation,'path':path} not in _json(permit['requests'])):
                    raise Rejected('canvas read scope')
                identity=str(uuid.uuid4());source_id='canvas-api:'+identity
                child_grant='canvas-api-source:'+identity
                digest=hashlib.sha256(page.content).hexdigest()
                meta=dict(profile=PROFILE,source_id=source_id,sha256=digest,origin=self.origin,
                    account_id=self.account_id,parent_grant=self._grant,parent_generation=generation,
                    operation=operation,request_path=path,acquired_at=now,
                    account_identity='configured-unverified',store_epoch=self._epoch)
                db.execute('INSERT INTO grants VALUES(?,1,1,?)',(child_grant,'canvas-api-source'))
                db.execute('INSERT INTO sources VALUES(?,?,?,?,?,1)',(source_id,page.content,PROFILE,digest,child_grant))
                db.execute('INSERT INTO source_acquisitions VALUES(?,?)',(source_id,json.dumps(meta)))
                if cancel.is_set():raise Rejected('canvas read cancelled')
                receipt=dict(meta,grant_id=child_grant,grant_generation=1,bytes=len(page.content),
                    status='canvas-api-source',coverage='one supplied API response; pagination unresolved',
                    contact_verified=False,recipient_bound=False,send_capable=False,schedule_eligible=False,effects=[])
        except Exception:
            failed=True
        finally:
            with self._lock:self._reads.pop(ticket,None)
            if client is not None:
                try:client.close()
                except Exception:failed=True
        if failed:raise Rejected('canvas source read refused')
        return receipt

    def forget(self,source_id):
        if type(source_id) is not str or not source_id.startswith('canvas-api:'):
            raise Rejected('canvas source unknown')
        try:valid=str(uuid.UUID(source_id[len('canvas-api:'):]))==source_id[len('canvas-api:'):]
        except ValueError:valid=False
        if not valid:raise Rejected('canvas source unknown')
        with self._lock,self.broker.ownership(),database(self.broker.task_path) as db:
            row=db.execute('SELECT s.grant_id,a.metadata FROM sources s JOIN source_acquisitions a ON a.source_id=s.id '
                'WHERE s.id=?',(source_id,)).fetchone()
            if row is None or _json(row['metadata']).get('parent_grant')!=self._grant:
                raise Rejected('canvas source unknown')
            db.execute('UPDATE grants SET active=0,generation=generation+1 WHERE id=? AND active=1',(row['grant_id'],))
        return {'status':'forgotten','source_id':source_id,'purge':'not-run'}


_TUTOR_PREFIX = 'canvas-assignment-tutor:'
_TUTOR_SCOPE = 'url:GET|/api/v1/courses/:course_id/assignments/:id'
_TUTOR_PURPOSE = 'local-tutoring'
_PLAN_PREVIEW_PURPOSE = 'local-assignment-planning-preview'


def _tutoring_permit(value):
    """Validate the exact persisted, content-free tutoring admission shape."""
    fields = {'profile', 'connection_id', 'connection_generation', 'course_id', 'assignment_id', 'attempt'}
    if type(value) is not dict:
        raise ValueError('tutoring permit')
    extra = set(value) - fields
    if (not fields <= set(value) or (extra and extra not in (
            {'local_model'}, {'local_model', 'question_number'}, {'local_model', 'source_lines'}, {'planning_preview'}))
            or ('local_model' in extra and value['local_model'] != 'this-mac-loopback')
            or ('question_number' in extra and (type(value['question_number']) is not str
                or not re.fullmatch('[1-9][0-9]{0,2}', value['question_number'])))
            or ('source_lines' in extra and not canvas_valid_source_lines(value['source_lines']))
            or ('planning_preview' in extra and value['planning_preview'] != 'this-chat')
            or value['profile'] != 'canvas-assignment-tutoring-v1'
            or type(value['connection_id']) is not str
            or not re.fullmatch(r'[A-Za-z0-9_-]{32}', value['connection_id'])
            or type(value['connection_generation']) is not int
            or not 1 <= value['connection_generation'] <= 2**63-1):
        raise ValueError('tutoring permit')
    for key in ('course_id', 'assignment_id'):
        if _identity(value[key])[0] != value[key]:
            raise ValueError('tutoring identifier')
    if value['attempt'] is not None and (type(value['attempt']) is not str
            or str(uuid.UUID(value['attempt'])) != value['attempt']):
        raise ValueError('tutoring attempt')
    return _path('assignment', value['course_id'], value['assignment_id'])


_QUESTION_HEADING = re.compile(
    r'^\s*(?:question\s+([1-9][0-9]{0,2})(?=\s*$|\s*[:)]|\s*[.-](?!\s*\d))|([1-9][0-9]{0,2})[.)]\s+)',
    re.IGNORECASE)


def canvas_valid_source_lines(value):
    return (type(value) is list and len(value) == 2 and all(type(line) is int for line in value)
            and 1 <= value[0] <= value[1] <= 100 and value[1] - value[0] < 40)


def canvas_question_range(text, number):
    """Select one explicit heading and stop before the next numbered heading."""
    marks = [(index, match[1] or match[2]) for index, line in enumerate(text.splitlines())
             if (match := _QUESTION_HEADING.match(line))]
    matches = [position for position, (_, label) in enumerate(marks) if label == number]
    if len(matches) != 1:
        raise Rejected('Canvas question label unavailable or ambiguous')
    position = matches[0]
    start = marks[position][0]
    end = marks[position + 1][0] if position + 1 < len(marks) else len(text.splitlines())
    return start, end


def canvas_focus_range(text, number=None, source_lines=None):
    if source_lines is None:
        return canvas_question_range(text, number)
    if not canvas_valid_source_lines(source_lines) or source_lines[1] > len(text.splitlines()):
        raise Rejected('Canvas source lines unavailable')
    return source_lines[0] - 1, source_lines[1]


class CanvasTutoringAdmissions:
    """One exact tutoring read per independently admitted, current connection.

    The durable row records the scope and attempted use. The live issue
    ticket is process-local. Reopening a database cannot restore this permit.
    Assignment content, credentials and learning state are never persisted.
    """

    def __init__(self, broker, auth, runtime=None):
        from .canvas_connection_setup import CanvasPublicAuthorization
        if type(auth) is not CanvasPublicAuthorization:
            raise Rejected('canvas tutoring configuration refused')
        self._broker = broker
        self._auth = auth
        self._runtime = runtime
        self._tickets = {}
        self._lock = threading.Lock()

    def issue(self, course_id, assignment_id, *, expected_connection,
              expected_generation, confirm_local_tutoring, confirm_admission_record,
              confirm_local_model=False, confirm_planning_preview=False, question=None, source_lines=None):
        if (type(confirm_local_tutoring) is not bool or type(confirm_planning_preview) is not bool
                or confirm_local_tutoring == confirm_planning_preview or confirm_admission_record is not True
                or type(confirm_local_model) is not bool or (confirm_local_model and confirm_planning_preview)
                or (question is not None and (not confirm_local_model or type(question) is not str
                    or not re.fullmatch('[1-9][0-9]{0,2}', question)))
                or (source_lines is not None and (not confirm_local_model or question is not None
                    or not canvas_valid_source_lines(source_lines)))
                or type(expected_connection) is not str or type(expected_generation) is not int):
            raise Rejected('canvas tutoring consent refused')
        state = self._auth.snapshot()
        if (state['phase'] != 'connected' or state['connection_id'] != expected_connection
                or state['generation'] != expected_generation or _TUTOR_SCOPE not in state['requested_scopes']):
            raise Rejected('canvas tutoring connection unavailable')
        permit = dict(profile='canvas-assignment-tutoring-v1', connection_id=expected_connection,
                      connection_generation=expected_generation, course_id=_identity(course_id)[0],
                      assignment_id=_identity(assignment_id)[0], attempt=None)
        if confirm_local_model:
            if self._runtime is None or self._runtime.status()['state'] != 'ready':
                raise Rejected('canvas local model unavailable')
            permit['local_model'] = 'this-mac-loopback'
            if question is not None:
                permit['question_number'] = question
            if source_lines is not None:
                permit['source_lines'] = source_lines.copy()
        if confirm_planning_preview:
            permit['planning_preview'] = 'this-chat'
        purpose = _PLAN_PREVIEW_PURPOSE if confirm_planning_preview else _TUTOR_PURPOSE
        path = _tutoring_permit(permit)
        grant_id = _TUTOR_PREFIX + str(uuid.uuid4())
        with self._lock, self._broker.ownership(), database(self._broker.task_path) as db:
            self._broker._require_current(db)
            if db.execute('SELECT count(*) FROM grants').fetchone()[0] >= 1000:
                raise Rejected('canvas tutoring permit capacity')
            epoch = db.execute("SELECT value FROM meta WHERE key='epoch'").fetchone()[0]
            now = db.execute("SELECT CAST(strftime('%s','now') AS INTEGER)").fetchone()[0]
            db.execute('INSERT INTO grants VALUES(?,1,1,?)', (grant_id, 'canvas-assignment-tutoring'))
            db.execute('INSERT INTO canvas_api_permits VALUES(?,?,?,?,?,?)',
                       (grant_id, state['origin'], state['user_id'], json.dumps(permit), now+300, epoch))
            # The database commit runs on exiting the context. A failed commit
            # can leave an inert memory ticket, which still cannot pass row checks.
            self._tickets[grant_id] = (state['origin'], state['user_id'], permit, epoch, now+300)
        return dict(grant_id=grant_id, grant_generation=1, origin=state['origin'],
                    user_id=state['user_id'], request_path=path, purpose=purpose)

    def _current(self, db, grant_id, ticket, attempt):
        self._broker._require_current(db)
        origin, user, permit, epoch, expiry = ticket
        row = db.execute('SELECT p.*,g.generation,g.active,g.capability FROM canvas_api_permits p '
                         'JOIN grants g ON g.id=p.grant_id WHERE p.grant_id=?', (grant_id,)).fetchone()
        current_epoch = db.execute("SELECT value FROM meta WHERE key='epoch'").fetchone()[0]
        now = db.execute("SELECT CAST(strftime('%s','now') AS INTEGER)").fetchone()[0]
        return (row is not None and row['active'] == 1 and row['generation'] == 1
                and row['capability'] == 'canvas-assignment-tutoring'
                and row['origin'] == origin and row['account_id'] == user
                and row['store_epoch'] == epoch == current_epoch and row['expires'] == expiry
                and now < expiry and _json(row['requests']) == dict(permit, attempt=attempt))

    def read(self, grant_id, *, cancel=None, _transport=None, question=None, source_lines=None, expected_digest=None):
        if type(grant_id) is not str or (cancel is not None and type(cancel) is not _EVENT):
            raise Rejected('canvas tutoring permit unavailable')
        attempt = str(uuid.uuid4())
        with self._lock:
            ticket = self._tickets.pop(grant_id, None)
            if ticket is None:
                raise Rejected('canvas tutoring permit unavailable')
            origin, user, permit, epoch, _ = ticket
            focused = question is not None or source_lines is not None
            if (question != permit.get('question_number') or source_lines != permit.get('source_lines')
                    or (expected_digest is not None) != focused or (focused and
                        (type(expected_digest) is not str or not re.fullmatch('[a-f0-9]{64}', expected_digest)))):
                raise Rejected('Canvas question review unavailable')
            path = _tutoring_permit(permit)
            with self._broker.ownership(), database(self._broker.task_path) as db:
                if not self._current(db, grant_id, ticket, None):
                    raise Rejected('canvas tutoring permit unavailable')
                db.execute('UPDATE canvas_api_permits SET requests=? WHERE grant_id=?',
                           (json.dumps(dict(permit, attempt=attempt)), grant_id))

        planning_preview = 'planning_preview' in permit
        purpose = _PLAN_PREVIEW_PURPOSE if planning_preview else _TUTOR_PURPOSE

        def admitted(*request):
            expected = (origin, user, permit['connection_id'], permit['connection_generation'],
                        _TUTOR_SCOPE, path, purpose)
            if request != expected:
                return False
            with self._broker.ownership(), database(self._broker.task_path) as db:
                return self._current(db, grant_id, ticket, attempt)

        def require_current():
            with self._broker.ownership(), database(self._broker.task_path) as db:
                state = self._auth.snapshot()
                if ((cancel is not None and cancel.is_set()) or not self._current(db, grant_id, ticket, attempt)
                        or state['phase'] != 'connected' or state['origin'] != origin
                        or state['user_id'] != user or state['connection_id'] != permit['connection_id']
                        or state['generation'] != permit['connection_generation']):
                    raise Rejected('canvas tutoring result no longer admitted')

        result = None
        failed = False
        try:
            result = self._auth.read_assignment_instructions(
                permit['course_id'], permit['assignment_id'], connection_id=permit['connection_id'],
                generation=permit['connection_generation'], user_id=user, admitted=admitted, cancel=cancel,
                _transport=_transport, **({"planning_preview": True} if planning_preview else {}))
            require_current()
            if 'local_model' in permit:
                from .broker import SourceSnapshot
                from .source_tutor import SourceTutor
                text = result['text']
                offset = 0
                task = 'Explain what this assignment asks the student to do. Preserve requirements and uncertainties.'
                if focused:
                    if result['resource_sha256'] != expected_digest:
                        raise Rejected('Canvas assignment changed after review')
                    offset, end = canvas_focus_range(text, question, source_lines)
                    if end > 100:
                        raise Rejected('Canvas question citation bound')
                    text = ''.join(text.splitlines(keepends=True)[offset:end])
                    task = 'Explain the selected passage and how to approach the work it describes. Preserve requirements and uncertainties.'
                    if question is not None:
                        result['question_number'] = question
                    else:
                        result['source_lines'] = source_lines.copy()
                content = text.encode('utf-8')
                if len(content) > 2048 or self._runtime.status()['state'] != 'ready':
                    raise Rejected('canvas local model unavailable')
                snapshot = SourceSnapshot(grant_id, content, 'canvas-inert-description-v1',
                                          hashlib.sha256(content).hexdigest(), grant_id, 1, epoch)
                tutor = SourceTutor(self._broker, self._runtime)
                prompt = tutor._prompt(text, task)
                if len(prompt.encode('utf-8')) > 7500:
                    raise Rejected('canvas local model context unavailable')
                require_current()
                completion = self._runtime.complete(prompt, max_tokens=384, timeout_seconds=22)
                require_current()
                explanation = tutor._result(snapshot, completion)
                result['explanation'] = dict(
                    answer=explanation['answer'],
                    evidence_ids=['u'+str(offset+int(item['unit_id'][1:])) for item in explanation['evidence']],
                    limit_ids=['u'+str(offset+int(item['unit_id'][1:])) for item in explanation['qualifications']])
            require_current()
            result['admission'] = dict(grant_id=grant_id, grant_generation=1,
                                       store_epoch=epoch, attempt=attempt)
        except Exception:
            failed = True
        if failed:
            raise Rejected('canvas tutoring read unavailable')
        return result


class CanvasAssignmentRetentionReview:
    """Own one pending save review derived from a real planning preview result.

    The control owner passes the private result before projecting it to chat.
    Only the opaque review ID crosses back from the confirmation surface.
    """

    def __init__(self, store, *, clock=time.monotonic):
        self._store = store
        self._clock = clock
        self._lock = threading.Lock()
        self._pending = None
        self._active = None

    def prepare(self, result, *, review_id=None):
        acquisition = result.get('acquisition', {})
        if (acquisition.get('purpose') != _PLAN_PREVIEW_PURPOSE
                or 'planning_claims' not in result
                or acquisition.get('request_path') != _path('assignment', result['course_id'], result['assignment_id'])
                or not re.fullmatch('[a-f0-9]{64}', result['resource_sha256'])):
            raise Rejected('canvas retention requires a current planning preview')
        if review_id is None:
            review_id = secrets.token_hex(16)
        self._store._receipt_id(review_id)
        with self._lock:
            self._cancel()
            # The pending record contains no title, date, instructions or credential.
            self._pending = (review_id, self._clock(), dict(
                course_id=result['course_id'], assignment_id=result['assignment_id'],
                resource_sha256=result['resource_sha256'], expected_connection=acquisition['connection_id'],
                expected_generation=acquisition['generation']), dict(acquisition), dict(result['admission']))
        return review_id

    def _cancel(self):
        self._pending = None
        if self._active is not None:
            self._active.set()

    def cancel(self):
        with self._lock:
            self._cancel()

    def confirm(self, review_id, *, confirmed, _transport=None):
        with self._lock:
            if self._pending is None or review_id != self._pending[0]:
                raise Rejected('canvas retention review unavailable')
            _, started, fields, acquisition, admission = self._pending
            self._pending = None
            if confirmed is not True or not 0 <= self._clock() - started <= 120:
                raise Rejected('canvas retention approval unavailable')
            event = threading.Event()
            self._active = event
        try:
            return self._store._save(review_id, **fields, confirm_retention=True, cancel=event,
                                     source_context=(acquisition, admission), _transport=_transport)
        finally:
            with self._lock:
                if self._active is event:
                    self._active = None


CANVAS_RETENTION_SELECTED_TABLES = frozenset((
    'selected_uploads', 'selected_calendar_uploads', 'selected_message_uploads',
    'selected_canvas_uploads', 'selected_canvas_course_uploads', 'selected_canvas_roster_uploads',
))
CANVAS_RETENTION_SUPPORTED_TABLES = CANVAS_RETENTION_SELECTED_TABLES | {
    'meta', 'grants', 'canvas_api_permits', 'canvas_assignment_retention',
    'local_user_statements', 'local_user_supersessions', 'local_planning_preferences',
    'sources', 'source_acquisitions', 'reviewed_obligations', 'reviewed_projection_context',
    'reviewed_canvas_context',
}
CANVAS_RETENTION_SELECTED_GRANTS = frozenset((
    'selected-text', 'selected-calendar', 'selected-gmail-message',
    'selected-canvas-assignment', 'selected-canvas-courses', 'selected-canvas-roster',
))


CANVAS_RETENTION_TABLE = '''CREATE TABLE canvas_assignment_retention(
    id TEXT PRIMARY KEY REFERENCES grants(id), epoch TEXT NOT NULL,
    account_binding TEXT NOT NULL, course_id TEXT NOT NULL, assignment_id TEXT NOT NULL,
    resource_sha256 TEXT NOT NULL, title TEXT NOT NULL,
    due_state TEXT NOT NULL CHECK (due_state IN ('missing','null','value')), due_at TEXT,
    preview_grant TEXT NOT NULL REFERENCES canvas_api_permits(grant_id),
    planning_review_id TEXT, planning_review_json TEXT, planning_revision INTEGER NOT NULL DEFAULT 0,
    CHECK ((due_state='value') = (due_at IS NOT NULL)),
    CHECK (planning_revision >= 0),
    CHECK ((planning_revision=0) = (planning_review_id IS NULL)),
    CHECK (planning_review_json IS NULL OR planning_review_id IS NOT NULL))'''


_CANVAS_REMINDER_LIMIT = 100


def parse_canvas_assignment_reminders(raw):
    """Validate the bounded reminder metadata without admitting source content."""
    from .planning_time import _zone

    if type(raw) is not str or len(raw) > 32768:
        raise ValueError()
    rows = json.loads(raw, object_pairs_hook=_pairs)
    if type(rows) is not dict or len(rows) > _CANVAS_REMINDER_LIMIT:
        raise ValueError()
    for key, row in rows.items():
        if (not re.fullmatch('[a-f0-9]{32}', key) or type(row) is not dict
                or set(row) != {'day', 'zone', 'epoch', 'revision'}
                or date.fromisoformat(row['day']).isoformat() != row['day']
                or str(uuid.UUID(row['epoch'])) != row['epoch']
                or type(row['revision']) is not int or not 0 <= row['revision'] < 2**63):
            raise ValueError()
        _zone(row['zone'])
    return rows


class CanvasAssignmentRetention:
    """Store one approved assignment projection in the owned local state.

    Only the private owner may supply the reviewed source digest and confirmation.
    This component does not add a public command or a reviewed planning input.
    """

    _CAPABILITY = 'canvas-assignment-local-planning-retention'
    _TABLE = 'canvas_assignment_retention'
    _PURPOSE = 'retain-assignment-for-local-planning'

    def __init__(self, broker, auth):
        from .canvas_connection_setup import CanvasPublicAuthorization

        if type(auth) is not CanvasPublicAuthorization:
            raise Rejected('canvas retention configuration refused')
        self._broker = broker
        self._auth = auth
        self._save_lock = threading.Lock()

    @staticmethod
    def _receipt_id(review_id):
        if type(review_id) is not str or not re.fullmatch('[a-f0-9]{32}', review_id):
            raise Rejected('canvas retention review unavailable')
        return 'canvas-assignment-retention:' + review_id

    @staticmethod
    def _epoch(db):
        return db.execute("SELECT value FROM meta WHERE key='epoch'").fetchone()[0]

    def _lookup(self, db, receipt_id):
        table = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                           (self._TABLE,)).fetchone()
        if table is None:
            return None
        return db.execute('''SELECT r.*, g.active, g.generation, g.capability
            FROM canvas_assignment_retention AS r LEFT JOIN grants AS g ON g.id=r.id
            WHERE r.id=?''', (receipt_id,)).fetchone()

    def _current(self, row, epoch, binding):
        if (row is None or row['epoch'] != epoch or row['account_binding'] != binding
                or row['active'] != 1 or row['generation'] != 1 or row['capability'] != self._CAPABILITY):
            raise Rejected('canvas retained assignment unavailable')
        return row

    @staticmethod
    def _view(row):
        from .canvas_assignment import _Invalid, _field

        try:
            _field({'name': row['title']}, 'name')
            due = _field({'due_at': row['due_at']}, 'due_at')
            if (row['due_state'] not in {'missing', 'null', 'value'}
                    or (row['due_state'] == 'value') != (due['state'] == 'value')
                    or not re.fullmatch('[a-f0-9]{64}', row['resource_sha256'])
                    or _identity(row['course_id'])[0] != row['course_id']
                    or _identity(row['assignment_id'])[0] != row['assignment_id']):
                raise ValueError()
        except (_Invalid, ValueError, TypeError):
            raise Rejected('canvas retained assignment malformed') from None
        return {key: row[key] for key in ('id', 'course_id', 'assignment_id', 'resource_sha256',
                                         'title', 'due_state', 'due_at')}

    def _require_reopenable_population(self, db):
        """Keep the supported retained state format usable after an exact save."""
        for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type='table'"):
            if name not in CANVAS_RETENTION_SUPPORTED_TABLES:
                quoted = '"' + name.replace('"', '""') + '"'
                if db.execute('SELECT 1 FROM ' + quoted + ' LIMIT 1').fetchone() is not None:
                    raise Rejected('canvas retention unsupported saved state')
        allowed = CANVAS_RETENTION_SELECTED_GRANTS | {self._CAPABILITY, 'canvas-assignment-tutoring'}
        if any(capability not in allowed for (capability,) in db.execute('SELECT capability FROM grants')):
            raise Rejected('canvas retention unsupported saved grants')
        with database(self._broker.provider_path) as provider:
            if provider.execute('SELECT 1 FROM effects LIMIT 1').fetchone() is not None:
                raise Rejected('canvas retention unsupported saved provider effects')

    def _save(self, review_id, *, course_id, assignment_id, resource_sha256,
              expected_connection, expected_generation, confirm_retention, cancel=None,
              source_context, _transport=None):
        if (confirm_retention is not True or type(resource_sha256) is not str
                or not re.fullmatch('[a-f0-9]{64}', resource_sha256)
                or (cancel is not None and type(cancel) is not _EVENT)):
            raise Rejected('canvas retention approval unavailable')
        receipt_id = self._receipt_id(review_id)
        course_id, assignment_id = _identity(course_id)[0], _identity(assignment_id)[0]
        path = _path('assignment', course_id, assignment_id)
        exact = (course_id, assignment_id, resource_sha256)
        account = dict(expected_connection=expected_connection, expected_generation=expected_generation)

        def require_store(db, epoch=None):
            self._broker._require_current(db)
            current_epoch = self._epoch(db)
            if ((epoch is not None and epoch != current_epoch) or (cancel is not None and cancel.is_set())):
                raise Rejected('canvas retention review expired')
            return current_epoch

        def require_preview(db, state, epoch):
            acquisition, admission = source_context
            if (acquisition['origin'] != state['origin'] or acquisition['user_id'] != state['user_id']
                    or admission['store_epoch'] != epoch or admission['grant_generation'] != 1):
                raise Rejected('canvas retention source context changed')
            row = db.execute("""SELECT p.*, g.active, g.generation, g.capability
                FROM canvas_api_permits AS p JOIN grants AS g ON g.id=p.grant_id
                WHERE p.grant_id=?""", (admission['grant_id'],)).fetchone()
            now = db.execute("SELECT CAST(strftime('%s','now') AS INTEGER)").fetchone()[0]
            expected_permit = dict(profile='canvas-assignment-tutoring-v1', connection_id=expected_connection,
                                   connection_generation=expected_generation, course_id=course_id,
                                   assignment_id=assignment_id, planning_preview='this-chat', attempt=admission['attempt'])
            if (row is None or row['store_epoch'] != epoch or row['expires'] <= now
                    or row['active'] != 1 or row['generation'] != 1
                    or row['capability'] != 'canvas-assignment-tutoring'
                    or row['origin'] != state['origin'] or row['account_id'] != state['user_id']
                    or _json(row['requests']) != expected_permit):
                raise Rejected('canvas retention preview withdrawn')

        def replay(row, epoch, binding):
            saved = self._current(row, epoch, binding)
            if tuple(saved[key] for key in ('course_id', 'assignment_id', 'resource_sha256')) != exact:
                raise Rejected('canvas retention review changed')
            return self._view(saved)

        if not self._save_lock.acquire(blocking=False):
            raise Rejected('canvas retention busy')
        try:
            with self._broker.ownership(), self._auth.assignment_account(**account) as (state, binding):
                with database(self._broker.task_path) as db:
                    epoch = require_store(db)
                    previous = self._lookup(db, receipt_id)
                    if previous is not None:
                        return replay(previous, epoch, binding)
                    require_preview(db, state, epoch)
                    self._require_reopenable_population(db)

            expected = (state['origin'], state['user_id'], expected_connection, expected_generation,
                        _TUTOR_SCOPE, path, self._PURPOSE)

            def admitted(*request):
                if request != expected:
                    return False
                with self._broker.ownership(), database(self._broker.task_path) as db:
                    require_store(db, epoch)
                    require_preview(db, state, epoch)
                    return self._lookup(db, receipt_id) is None

            claims = self._auth.read_assignment_for_retention(
                course_id, assignment_id, connection_id=expected_connection, generation=expected_generation,
                user_id=state['user_id'], admitted=admitted, cancel=cancel, _transport=_transport)
            if claims['resource_sha256'] != resource_sha256:
                raise Rejected('canvas assignment changed; review it again')
            with self._broker.ownership(), self._auth.assignment_account(**account) as (_, current_binding):
                with database(self._broker.task_path) as db:
                    require_store(db, epoch)
                    if current_binding != binding:
                        raise Rejected('canvas retention account changed')
                    previous = self._lookup(db, receipt_id)
                    if previous is not None:
                        return replay(previous, epoch, binding)
                    require_preview(db, state, epoch)
                    self._require_reopenable_population(db)
                    db.execute('BEGIN IMMEDIATE')
                    db.execute(CANVAS_RETENTION_TABLE.replace('CREATE TABLE ', 'CREATE TABLE IF NOT EXISTS ', 1))
                    if db.execute('SELECT count(*) FROM grants').fetchone()[0] >= 1000:
                        raise Rejected('canvas retention capacity')
                    db.execute('INSERT INTO grants VALUES(?,1,1,?)', (receipt_id, self._CAPABILITY))
                    db.execute('''INSERT INTO canvas_assignment_retention
                        (id,epoch,account_binding,course_id,assignment_id,resource_sha256,
                         title,due_state,due_at,preview_grant) VALUES(?,?,?,?,?,?,?,?,?,?)''',
                               (receipt_id, epoch, binding, *exact, claims['title'],
                                claims['due_state'], claims['due_at'], source_context[1]['grant_id']))
                    require_store(db, epoch)
                    return self._view(self._lookup(db, receipt_id))
        finally:
            self._save_lock.release()

    def _retained(self, db, review_id, binding):
        self._broker._require_current(db)
        return self._current(self._lookup(db, self._receipt_id(review_id)), self._epoch(db), binding)

    def read(self, review_id, *, expected_connection, expected_generation):
        with self._broker.ownership(), self._auth.assignment_account(
                expected_connection=expected_connection, expected_generation=expected_generation) as (_, binding):
            with database(self._broker.task_path) as db:
                return self._view(self._retained(db, review_id, binding))

    @staticmethod
    def _reminders(db):
        row = db.execute("SELECT value FROM meta WHERE key='canvas_assignment_reminders'").fetchone()
        return parse_canvas_assignment_reminders(row[0]) if row else {}

    @staticmethod
    def _write_reminders(db, rows):
        if rows:
            db.execute("INSERT OR REPLACE INTO meta VALUES('canvas_assignment_reminders', ?)",
                       (json.dumps(rows, separators=(',', ':')),))
        else:
            db.execute("DELETE FROM meta WHERE key='canvas_assignment_reminders'")

    def _drop_reminder(self, db, review_id):
        reminders = self._reminders(db)
        if review_id in reminders:
            del reminders[review_id]
            self._write_reminders(db, reminders)

    def assignment_reminder(self, review_id, *, expected_connection, expected_generation,
                            expected_revision, resource_sha256, action="read",
                            day=None, zone=None, human_confirmed=False):
        """Read or change a local date reminder using current retained assignment evidence."""
        from .planning_time import TimeFault, _zone

        if (action not in ("read", "save", "remove") or
                (action != "read" and human_confirmed is not True) or
                (action != "save" and (day is not None or zone is not None))):
            raise Rejected("canvas assignment reminder approval unavailable")
        with self._broker.ownership(), self._auth.assignment_account(
                expected_connection=expected_connection, expected_generation=expected_generation) as (_, binding):
            with database(self._broker.task_path) as db:
                row = self._retained(db, review_id, binding)
                if (type(expected_revision) is not int or row['planning_revision'] != expected_revision
                        or row['resource_sha256'] != resource_sha256):
                    raise Rejected("canvas assignment reminder source changed")
                reminders = self._reminders(db)
                current = reminders.get(review_id)
                if action == "save":
                    try:
                        if (type(day) is not str or date.fromisoformat(day).isoformat() != day
                                or row['due_state'] != 'value' or row['due_at'].endswith('-00:00')):
                            raise ValueError()
                        tz = _zone(zone)
                        deadline = datetime.fromisoformat(row['due_at'].replace('Z', '+00:00'))
                        now = datetime.fromtimestamp(self._broker.clock(), tz)
                        if deadline <= now or not now.date() <= date.fromisoformat(day) <= deadline.astimezone(tz).date():
                            raise ValueError()
                    except (TypeError, ValueError, TimeFault):
                        raise Rejected("canvas assignment reminder date unavailable") from None
                    if current is None and len(reminders) >= _CANVAS_REMINDER_LIMIT:
                        raise Rejected("canvas assignment reminder capacity")
                    current = reminders[review_id] = dict(day=day, zone=zone, epoch=row['epoch'],
                                                          revision=expected_revision)
                    self._write_reminders(db, reminders)
                elif action == "remove":
                    reminders.pop(review_id, None)
                    self._write_reminders(db, reminders)
                    current = None
                if current and (current['epoch'] != row['epoch'] or current['revision'] != expected_revision):
                    current = None
                return {'reminder': {key: current[key] for key in ('day', 'zone')} if current else None,
                        'effects': []}

    def assignment_view_guard(self):
        """Recheck the observed owner before publishing a local assignment view."""
        def binding():
            state = self._auth.snapshot()
            return tuple(state[key] for key in ("phase", "origin", "connection_id", "generation", "user_id"))

        owner = binding()

        def current():
            if binding() != owner:
                raise Rejected("canvas-assignment-account-changed")

        return current

    def due_reminders(self):
        """Project due reminders for the current Canvas account using local state only."""
        return self._reminders_by_date(upcoming=False)

    def upcoming_reminders(self):
        """Project future reminders for the current Canvas account using local state only."""
        return self._reminders_by_date(upcoming=True)

    def _reminders_by_date(self, *, upcoming):
        from .planning_time import _zone

        state = self._auth.snapshot()
        if state['phase'] != 'connected':
            return []
        with self._broker.ownership(), self._auth.assignment_account(
                expected_connection=state['connection_id'], expected_generation=state['generation']) as (_, binding):
            with database(self._broker.task_path) as db:
                self._broker._require_current(db)
                now = self._broker.clock()
                matching = []
                for review_id, reminder in self._reminders(db).items():
                    today = datetime.fromtimestamp(now, _zone(reminder['zone'])).date()
                    if (date.fromisoformat(reminder['day']) > today) != upcoming:
                        continue
                    try:
                        row = self._retained(db, review_id, binding)
                    except Rejected:
                        continue
                    if reminder['epoch'] == row['epoch'] and reminder['revision'] == row['planning_revision']:
                        matching.append(dict(title=self._view(row)['title'], day=reminder['day'], zone=reminder['zone']))
                return sorted(matching, key=lambda row: (row['day'], row['title'], row['zone']))

    def list_retained(self, *, expected_connection, expected_generation, limit=50, offset=0,
                      include_planning=False, course_id=None, assignment_id=None):
        """List active records in the verified account, optionally for an exact assignment."""
        from .canvas_assignment import _Invalid

        if course_id is not None or assignment_id is not None:
            try:
                if _identity(course_id)[0] != course_id or _identity(assignment_id)[0] != assignment_id:
                    raise _Invalid("assignment identity")
            except _Invalid:
                raise Rejected("canvas retained assignment identity") from None
        if (type(limit) is not int or not 1 <= limit <= 100
                or type(offset) is not int or not 0 <= offset <= 1000 or type(include_planning) is not bool):
            raise Rejected('canvas retention list limit')
        with self._broker.ownership(), self._auth.assignment_account(
                expected_connection=expected_connection, expected_generation=expected_generation) as (_, binding):
            with database(self._broker.task_path) as db:
                self._broker._require_current(db)
                if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                                  (self._TABLE,)).fetchone():
                    return {'items': [], 'truncated': False}
                rows = db.execute("""SELECT r.* FROM canvas_assignment_retention AS r
                    JOIN grants AS g ON g.id=r.id WHERE r.epoch=? AND r.account_binding=?
                    AND g.active=1 AND g.generation=1 AND g.capability=?
                    AND (? IS NULL OR (r.course_id=? AND r.assignment_id=?))
                    ORDER BY r.rowid DESC LIMIT ? OFFSET ?""",
                    (self._epoch(db), binding, self._CAPABILITY, course_id, course_id, assignment_id,
                     limit+1, offset)).fetchall()
                items = []
                for row in rows[:limit]:
                    item = dict(self._view(row), planning_revision=row['planning_revision'],
                                planning_reviewed=row['planning_review_json'] is not None)
                    if include_planning:
                        summary = None
                        if item['planning_reviewed']:
                            normalized = self._review_fields(item['title'], _json(row['planning_review_json']))
                            summary = {k:normalized[k] for k in ('earliest','deadline','minutes')}
                            summary['schedule_eligible'] = self._schedule_eligible(normalized)
                        item['planning_summary'] = summary
                    items.append(item)
                return {'items': items, 'truncated': len(rows) > limit}

    @staticmethod
    def _review_fields(title, human):
        from .reviewed_inputs import validate_human

        result = validate_human(title, human)
        if result['role'] != 'assignment-due':
            raise Rejected('canvas retained assignment requires assignment planning fields')
        return result

    @staticmethod
    def _schedule_eligible(normalized):
        # A saved Canvas review can keep uncertainty without reserving time for it.
        return normalized['schedule_eligible'] and normalized['signup'] != 'unknown'

    def admit_planning(self, review_id, planning_review_id, human, *, expected_revision, resource_sha256,
                       expected_connection, expected_generation, confirm_planning):
        """Save human-entered planning fields under a separate explicit review."""
        self._receipt_id(planning_review_id)
        if confirm_planning is not True or type(expected_revision) is not int or expected_revision < 0:
            raise Rejected('canvas planning approval unavailable')
        with self._broker.ownership(), self._auth.assignment_account(
                expected_connection=expected_connection, expected_generation=expected_generation) as (_, binding):
            with database(self._broker.task_path) as db:
                row = self._retained(db, review_id, binding)
                source = self._view(row)
                if source['resource_sha256'] != resource_sha256:
                    raise Rejected('canvas planning source changed')
                normalized = self._review_fields(source['title'], human)
                raw = json.dumps({key: normalized[key] for key in human}, sort_keys=True,
                                 separators=(',', ':'), ensure_ascii=False)
                revision = row['planning_revision']
                if row['planning_review_id'] == planning_review_id:
                    if row['planning_review_json'] != raw:
                        raise Rejected('canvas planning review changed or withdrawn')
                else:
                    if revision != expected_revision or revision >= 2**63-1:
                        raise Rejected('canvas planning review changed')
                    revision += 1
                    self._drop_reminder(db, review_id)
                    db.execute('''UPDATE canvas_assignment_retention SET planning_review_id=?,
                        planning_review_json=?,planning_revision=? WHERE id=?''',
                               (planning_review_id, raw, revision, row['id']))
                return {'id': row['id'], 'revision': revision, 'authority': 'proposal-only',
                        'schedule_eligible': self._schedule_eligible(normalized)}

    def planning_input(self, review_id, *, expected_connection, expected_generation,
                       expected_revision=None, resource_sha256=None):
        from .reviewed_inputs import planning_record

        with self._broker.ownership(), self._auth.assignment_account(
                expected_connection=expected_connection, expected_generation=expected_generation) as (_, binding):
            with database(self._broker.task_path) as db:
                row = self._retained(db, review_id, binding)
                source = self._view(row)
                if expected_revision is not None or resource_sha256 is not None:
                    if (type(expected_revision) is not int or row['planning_revision'] != expected_revision
                            or source['resource_sha256'] != resource_sha256):
                        raise Rejected('canvas planning review changed')
                raw = row['planning_review_json']
                if raw is None:
                    raise Rejected('canvas retained assignment has no current planning review')
                normalized = self._review_fields(source['title'], _json(raw))
                return planning_record(row['id'], normalized) if self._schedule_eligible(normalized) else {
                    'hard': [], 'work': []}

    def withdraw_planning(self, review_id, *, expected_revision, expected_connection, expected_generation,
                          resource_sha256=None):
        with self._broker.ownership(), self._auth.assignment_account(
                expected_connection=expected_connection, expected_generation=expected_generation) as (_, binding):
            with database(self._broker.task_path) as db:
                row = self._retained(db, review_id, binding)
                if (type(expected_revision) is not int or row['planning_revision'] != expected_revision
                        or row['planning_review_json'] is None or expected_revision >= 2**63-1
                        or resource_sha256 is not None and row['resource_sha256'] != resource_sha256):
                    raise Rejected('canvas planning review changed')
                self._drop_reminder(db, review_id)
                db.execute('''UPDATE canvas_assignment_retention SET planning_review_json=NULL,
                    planning_revision=planning_revision+1 WHERE id=?''', (row['id'],))
        return {'id': row['id'], 'revision': expected_revision+1, 'status': 'withdrawn'}

    def forget(self, review_id, *, expected_connection, expected_generation,
               expected_revision=None, resource_sha256=None):
        receipt_id = self._receipt_id(review_id)
        with self._broker.ownership(), self._auth.assignment_account(
                expected_connection=expected_connection, expected_generation=expected_generation) as (_, binding):
            with database(self._broker.task_path) as db:
                self._broker._require_current(db)
                row = self._lookup(db, receipt_id)
                if (row is None or row['epoch'] != self._epoch(db) or row['account_binding'] != binding
                        or row['capability'] != self._CAPABILITY):
                    raise Rejected('canvas retained assignment unavailable')
                if expected_revision is not None or resource_sha256 is not None:
                    self._current(row, self._epoch(db), binding)
                    if (type(expected_revision) is not int or row['planning_revision'] != expected_revision
                            or row['resource_sha256'] != resource_sha256):
                        raise Rejected('canvas saved assignment changed')
                self._drop_reminder(db, review_id)
                db.execute('UPDATE grants SET active=0,generation=generation+1 WHERE id=? AND active=1',
                           (receipt_id,))
                db.execute("""UPDATE canvas_assignment_retention SET title='', due_state='missing',
                    due_at=NULL, planning_review_json=NULL WHERE id=?""", (receipt_id,))
        return {'id': receipt_id, 'status': 'forgotten', 'physical_purge': 'not-run'}
