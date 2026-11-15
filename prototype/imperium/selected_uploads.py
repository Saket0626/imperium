"""Explicit selected-text payload admission and session cancellation.

No path opening or folder index. Consent flags are cooperating UI assertions,
not identity authentication. Same-user hostile code is outside this boundary.
"""
import copy
import hashlib
import json
import threading
import uuid

from .broker import database, Rejected
from .runtime import RuntimeFault
from .selected_text import _TOTAL_CAP as TEXT_UPLOAD_CAP, validate_upload
from .source_answers import SourceAnswers
from .source_draft import SourceDraft
from .source_quote_request import SourceQuoteRequest
from .tutor_followup import TutorFollowup
from .contact_drafts import ContactDraftSession
from .source_obligations import SourceObligations


def _identity(value):
    try:
        if type(value) is not str or str(uuid.UUID(value)) != value:raise ValueError()
    except (ValueError, TypeError, AttributeError):
        raise RuntimeFault('attachment-id') from None
    return value


class SelectedUploads:
    def __init__(self, broker, kind='text'):
        if kind not in ('text','calendar','message','canvas','canvas-courses','canvas-roster'):raise RuntimeFault('attachment-kind')
        self.broker=broker
        self.kind=kind
        self.table={'text':'selected_uploads','calendar':'selected_calendar_uploads','message':'selected_message_uploads','canvas':'selected_canvas_uploads','canvas-courses':'selected_canvas_course_uploads','canvas-roster':'selected_canvas_roster_uploads'}[kind]
        self.capability={'text':'selected-text','calendar':'selected-calendar','message':'selected-gmail-message','canvas':'selected-canvas-assignment','canvas-courses':'selected-canvas-courses','canvas-roster':'selected-canvas-roster'}[kind]
        self.prefix={'text':'selected:','calendar':'calendar:','message':'message:','canvas':'canvas:','canvas-courses':'canvas-courses:','canvas-roster':'canvas-roster:'}[kind]
        self.grant_prefix={'text':'upload:','calendar':'calendar-upload:','message':'message-upload:','canvas':'canvas-upload:','canvas-courses':'canvas-courses-upload:','canvas-roster':'canvas-roster-upload:'}[kind]
        self.revision=self.capability+'-v1'
        self._initialize()

    def _validator(self, filename, chunks, human_selected):
        if self.kind=='text':return validate_upload(filename,chunks,human_selected)
        if self.kind=='message':
            from .selected_gmail import validate_message_upload
            return validate_message_upload(filename,chunks,human_selected)
        if self.kind in ('canvas-courses','canvas-roster'):
            from .selected_canvas import validate_canvas_courses_upload, validate_canvas_roster_upload
            parser=validate_canvas_courses_upload if self.kind=='canvas-courses' else validate_canvas_roster_upload
            return parser(filename,chunks,human_selected)
        if self.kind=='canvas':
            from .selected_canvas import validate_canvas_upload
            return validate_canvas_upload(filename,chunks,human_selected)
        from .selected_calendar import validate_calendar_upload
        return validate_calendar_upload(filename,chunks,human_selected)

    def _initialize(self):
        with self.broker.ownership(),database(self.broker.task_path) as db:
            db.execute(f'''CREATE TABLE IF NOT EXISTS {self.table}(
                id TEXT PRIMARY KEY,filename TEXT NOT NULL,sha256 TEXT NOT NULL,
                source_id TEXT NOT NULL,grant_id TEXT NOT NULL,origin TEXT NOT NULL)''')

    def admit(self, identity, filename, chunks, human_selected, acknowledged):
        identity=_identity(identity)
        if acknowledged is not True:raise RuntimeFault('attachment-acknowledgement')
        record=self._validator(filename,chunks,human_selected)
        source_id,grant_id=self.prefix+identity,self.grant_prefix+identity
        with self.broker.ownership(),database(self.broker.task_path) as db:
            self.broker._require_current(db)
            old=db.execute(f'SELECT * FROM {self.table} WHERE id=?',(identity,)).fetchone()
            if old:
                if old['filename']!=record.filename or old['sha256']!=record.sha256:
                    raise RuntimeFault('attachment-replay-conflict')
                return self._receipt(db,old,True)
            if db.execute('SELECT 1 FROM grants WHERE id=?',(grant_id,)).fetchone() or db.execute(
                    'SELECT 1 FROM sources WHERE id=?',(source_id,)).fetchone():
                raise RuntimeFault('attachment-identity-conflict')
            # One owned transaction. Never call nested public grant/register APIs.
            db.execute('INSERT INTO grants VALUES(?,1,1,?)',(grant_id,self.capability))
            db.execute('INSERT INTO sources VALUES(?,?,?,?,?,1)',
                (source_id,record.content,self.revision,record.sha256,grant_id))
            metadata={'origin':record.origin,'basename':record.filename,'bytes':len(record.content),
                'sha256':record.sha256,'human_selected':True,'acknowledged':True,
                'scope':'this supplied '+self.kind+' only; no path, folder watch or external destination'}
            db.execute('INSERT INTO source_acquisitions VALUES(?,?)',(source_id,json.dumps(metadata)))
            db.execute(f'INSERT INTO {self.table} VALUES(?,?,?,?,?,?)',
                (identity,record.filename,record.sha256,source_id,grant_id,record.origin))
            row=db.execute(f'SELECT * FROM {self.table} WHERE id=?',(identity,)).fetchone()
            return self._receipt(db,row,False)

    def _receipt(self, db, row, replay=False):
        source=db.execute('SELECT * FROM sources WHERE id=?',(row['source_id'],)).fetchone()
        grant=db.execute('SELECT * FROM grants WHERE id=?',(row['grant_id'],)).fetchone()
        eligible=bool(self.broker._store_current(db) and source and grant and grant['active'] and
            grant['capability']==self.capability and source['revision']==self.revision and source['grant_id']==row['grant_id'] and
            source['generation']==grant['generation'] and source['sha256']==row['sha256'] and
            type(source['content']) is bytes and len(source['content'])<=16384 and
            hashlib.sha256(source['content']).hexdigest()==row['sha256'])
        return {'status':'attachment-stored','id':row['id'],'filename':row['filename'],
            'source_id':row['source_id'],'grant_id':row['grant_id'],'sha256':row['sha256'],
            'origin':row['origin'],'kind':self.kind,'eligible':eligible,'idempotent':replay,
            'retrieval':'available' if eligible else 'excluded','purge':'not-run',
            'scope':'one caller-supplied local '+self.kind+' payload; no filesystem or account access'}

    def receipt(self, identity):
        identity=_identity(identity)
        with self.broker.ownership(),database(self.broker.task_path) as db:
            row=db.execute(f'SELECT * FROM {self.table} WHERE id=?',(identity,)).fetchone()
            if not row:raise RuntimeFault('attachment-unknown')
            return self._receipt(db,row)

    def inspect(self):
        with self.broker.ownership(),database(self.broker.task_path) as db:
            rows=db.execute(f'SELECT * FROM {self.table} ORDER BY rowid DESC LIMIT 101').fetchall()
            return {'status':'attachments','items':[self._receipt(db,row) for row in rows[:100]],
                'truncated':len(rows)>100,'content':'excluded'}

    def forget(self, identity):
        identity=_identity(identity)
        with self.broker.ownership(),database(self.broker.task_path) as db:
            row=db.execute(f'SELECT * FROM {self.table} WHERE id=?',(identity,)).fetchone()
            if not row:raise RuntimeFault('attachment-unknown')
            db.execute('UPDATE grants SET active=0,generation=generation+1 WHERE id=? AND active=1',(row['grant_id'],))
            return {'status':'attachment-forgotten','id':identity,'retrieval':'excluded','purge':'not-run'}


class UploadSession:
    def __init__(self, broker, runtime):
        self.store=SelectedUploads(broker)
        self.calendars=SelectedUploads(broker,'calendar')
        self.messages=SelectedUploads(broker,'message')
        self.canvas=SelectedUploads(broker,'canvas')
        self.canvas_courses=SelectedUploads(broker,'canvas-courses')
        self.canvas_rosters=SelectedUploads(broker,'canvas-roster')
        self.answers=SourceAnswers(broker,runtime)
        self.tutoring=TutorFollowup(broker,runtime)
        self.drafting=SourceDraft(broker,runtime)
        self.quoting=SourceQuoteRequest(broker)
        self.contacts=ContactDraftSession(broker)
        self.obligations=SourceObligations(broker,runtime)
        self._lock=threading.Lock()
        self._generation=0
        self._closed=False
        self._prepared={}
        self._candidate_result=None
        self._projection_cancel=None
        self._turn_cancel=None
        self._projection_result=None
        self._course_review=self._course_choice=self._roster_review=None

    def _drop_course(self):
        self._course_review=self._course_choice=self._roster_review=None

    def _current(self, generation):
        if self._closed:raise RuntimeFault('attachment-closed')
        if generation!=self._generation:raise RuntimeFault('attachment-canceled')

    def prepare(self, filename, kind="text"):
        # Validate the label using the pure validator; no placeholder is stored.
        self._store(kind)
        if kind in ('canvas','canvas-courses','canvas-roster'):
            from .selected_canvas import canvas_filename
            name=canvas_filename(filename)
        elif kind=='message':
            from .selected_gmail import message_filename
            name=message_filename(filename)
        elif kind=='calendar':
            from .selected_calendar import validate_calendar_upload
            # Valid empty calendar for label validation only, never stored.
            name=validate_calendar_upload(filename,['BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:prepare\r\nEND:VCALENDAR\r\n'],True).filename
        else:name=validate_upload(filename,['preparation label check'],True).filename
        with self._lock:
            self._current(self._generation)
            if len(self._prepared)>=64:raise RuntimeFault('attachment-session-limit')
            if self._turn_cancel is not None:self._turn_cancel.set()
            self.tutoring.cancel()
            self.contacts.cancel()
            if kind=='canvas-roster':
                if self._course_choice is not None:self._course_current()
                self._course_review=self._roster_review=None
            else:self._drop_course()
            self._generation+=1
            self._prepared={key:(self._generation,name,profile) for key,(_,name,profile) in self._prepared.items()}
            identity=str(uuid.uuid4())
            self._prepared[identity]=(self._generation,name,kind)
            return {'status':'attachment-prepared','id':identity,'filename':name,'kind':kind}

    def admit(self, identity, filename, chunks, human_selected, acknowledged, kind="text"):
        identity=_identity(identity)
        store=self._store(kind)
        with self._lock:
            self._current(self._generation)
            prepared=self._prepared.get(identity)
            if not prepared or prepared!=(self._generation,filename,kind):raise RuntimeFault('attachment-canceled')
            return store.admit(identity,filename,chunks,human_selected,acknowledged)

    def cancel(self, close=False):
        with self._lock:
            self.tutoring.cancel(close=close)
            self.contacts.cancel(close=close)
            self._drop_course()
            if self._projection_cancel is not None:self._projection_cancel.set()
            if self._turn_cancel is not None:self._turn_cancel.set()
            self._generation+=1
            self._closed=self._closed or close
            self._prepared.clear()
            self._candidate_result=None
            self._projection_result=None

    def close(self):self.cancel(close=True)

    def inspect(self, kind="text"):
        with self._lock:
            self._current(self._generation)
            return self._store(kind).inspect()

    def forget(self, identity, kind="text"):
        with self._lock:
            self._current(self._generation)
            self.tutoring.cancel()
            self.contacts.cancel()
            self._drop_course()
            if self._projection_cancel is not None:self._projection_cancel.set()
            if self._turn_cancel is not None:self._turn_cancel.set()
            result=self._store(kind).forget(identity)
            self._generation+=1;self._prepared.clear();self._candidate_result=None;self._projection_result=None
            return result

    def text_preview(self, identity, sha256):
        """Return the complete, explicitly selected text for local inspection."""
        def read(source_id):
            snapshot = self.answers.broker.source_snapshot(source_id)
            if snapshot.sha256 != sha256:
                raise RuntimeFault("attachment-text-changed")
            if len(snapshot.content) > TEXT_UPLOAD_CAP:
                raise RuntimeFault("attachment-text-preview-bound")
            try:
                text = snapshot.content.decode("utf-8")
            except UnicodeError:
                raise RuntimeFault("source-encoding") from None
            self.answers.broker.validate_source_snapshot(snapshot)
            return {"status": "attachment-text-preview", "text": text, "effects": []}
        return self._read(identity, read, expected_sha256=sha256)

    def answer(self, identity, question):
        return self._text_turn(identity, question, self.answers)

    def tutor(self, identity, question):
        return self._text_turn(identity, question, self.tutoring)

    def tutor_followup(self, identity, turn_id, question):
        return self._text_turn(identity, question, self.tutoring, turn_id)

    def _text_turn(self, identity, question, reader, turn_id=None):
        # A new text turn owns a cancellation generation, as message turns do.
        with self._lock:
            self._current(self._generation)
            self.contacts.cancel()
            self._drop_course()
            if reader is not self.tutoring or turn_id is None:self.tutoring.cancel()
            if self._turn_cancel is not None:self._turn_cancel.set()
            if self._projection_cancel is not None:self._projection_cancel.set()
            self._generation+=1
            generation=self._generation
            event=self._turn_cancel=threading.Event()
            self._prepared.clear();self._candidate_result=None;self._projection_result=None
            prepared=None
            if reader is self.tutoring:
                receipt=self.store.receipt(identity)
                if not receipt['eligible']:raise RuntimeFault('attachment-excluded')
                prepared=self.tutoring.begin(receipt['source_id'],question,turn_id,event)
        try:
            return self._read(identity, lambda source_id: prepared() if prepared is not None else reader.answer(source_id,question,event),generation=generation)
        except Exception:
            with self._lock:
                if generation==self._generation and prepared is not None:self.tutoring.cancel()
            raise

    def contact_preview(self,identity,kind):
        return self._contact_step(identity,kind,lambda source:self.contacts.preview(source))

    def contact_bind(self,identity,kind,review_id,index,human_selected,acknowledged):
        return self._contact_step(identity,kind,lambda source:self.contacts.bind(review_id,source,index,human_selected,acknowledged))

    def local_draft(self,identity,kind,binding_id,body):
        return self._contact_step(identity,kind,lambda source:self.contacts.draft(binding_id,source,body))

    def model_draft(self,wording_id,recipient_id,recipient_kind,binding_id,purpose):
        return self._bound_source_draft(wording_id,recipient_id,recipient_kind,binding_id,purpose,
                                        self.drafting,'local-model-draft','bound-local-model-draft-v1')

    def quoted_draft(self,wording_id,recipient_id,recipient_kind,binding_id,purpose):
        return self._bound_source_draft(wording_id,recipient_id,recipient_kind,binding_id,purpose,
                                        self.quoting,'local-quote-draft','bound-local-quote-request-v1')

    def _bound_source_draft(self,wording_id,recipient_id,recipient_kind,binding_id,purpose,reader,status,profile):
        """Read outside locks, then recheck every selected source together."""
        canvas=recipient_kind=='canvas-roster' and reader is self.quoting
        if recipient_kind not in ('text','message') and not canvas:raise RuntimeFault('contact-kind')
        broker=self.answers.broker
        def key(s):return (s.source_id,s.revision,s.sha256,s.generation,s.store_epoch)
        def envelope(s):return (s['source_id'],s['revision'],s['sha256'],s['grant_generation'],s['store_epoch'])
        def recipient():
            chosen=self._course_current() if canvas else None
            if canvas and (not self._roster_review or self._roster_review[0]!=recipient_id
                    or self._roster_review[2]!=self._course_choice[0]):raise RuntimeFault('course-stale')
            receipt=self._store(recipient_kind).receipt(recipient_id)
            if not receipt['eligible']:raise RuntimeFault('attachment-excluded')
            result=self.contacts.resolve(binding_id,receipt['source_id'])
            snap=broker.source_snapshot(receipt['source_id'])
            if (snap.revision!={'text':'selected-text-v1','message':'selected-gmail-message-v1','canvas-roster':'selected-canvas-roster-v1'}[recipient_kind]
                    or envelope(result['source'])!=key(snap) or receipt['sha256']!=snap.sha256):
                raise RuntimeFault('contact-stale')
            if canvas:
                if key(snap)!=self._roster_review[1]:raise RuntimeFault('course-stale')
                result=dict(result,course_choice_id=self._course_choice[0],chosen_course=chosen[2],
                            course_source=self._canvas_envelope(chosen[0]))
            return dict(result,attachment=receipt),snap,chosen
        with self._lock:
            self._current(self._generation)
            if not canvas:self._drop_course()
            self.tutoring.cancel()
            if self._turn_cancel is not None:self._turn_cancel.set()
            if self._projection_cancel is not None:self._projection_cancel.set()
            self._generation+=1;generation=self._generation
            event=self._turn_cancel=threading.Event()
            self._prepared.clear();self._candidate_result=self._projection_result=None
        try:
            with self._lock:
                self._current(generation)
                attachment=self.store.receipt(wording_id)
                if not attachment['eligible']:raise RuntimeFault('attachment-excluded')
                snapshot=broker.source_snapshot(attachment['source_id'])
                if snapshot.revision!='selected-text-v1' or snapshot.sha256!=attachment['sha256']:
                    raise RuntimeFault('contact-stale')
                before,recipient_snapshot,chosen=recipient()
                self._current(generation)
                if event.is_set() or self._turn_cancel is not event:raise RuntimeFault('attachment-canceled')
            result=reader.draft(attachment['source_id'],purpose,event)
            with self._lock:
                self._current(generation)
                for row in result['evidence']+result['qualifications']:
                    if envelope(row['citation'])!=key(snapshot):raise RuntimeFault('contact-stale')
                latest=self.store.receipt(wording_id)
                if latest!=attachment or not latest['eligible']:raise RuntimeFault('attachment-excluded')
                after,current_recipient,current_chosen=recipient()
                if (key(current_recipient)!=key(recipient_snapshot) or
                        after['candidate']!=before['candidate'] or after['source']!=before['source']):
                    raise RuntimeFault('contact-stale')
                if canvas:
                    if (current_chosen!=chosen or after['course_choice_id']!=before['course_choice_id']):
                        raise RuntimeFault('course-stale')
                    broker.validate_sources(chosen[0],recipient_snapshot,snapshot)
                else:broker.validate_source_pair(snapshot,recipient_snapshot)
                self.contacts.verify(binding_id,recipient_snapshot.source_id)
                self._current(generation)
                if event.is_set() or self._turn_cancel is not event:raise RuntimeFault('attachment-canceled')
                extra=({k:after[k] for k in ('course_choice_id','chosen_course','course_source')} if canvas else {})
                return dict(status=status,profile=profile,
                            wording=result,attachment=attachment,recipient=after,
                            contact_verified=False,account_write=False,send_capable=False,
                            schedule_eligible=False,time=None,effects=[],**extra)
        except Exception:
            with self._lock:
                if generation==self._generation:
                    self.contacts.cancel()
                    if canvas:self._drop_course()
            raise

    def _contact_step(self,identity,kind,operation):
        if kind not in ('text','message','canvas-roster'):raise RuntimeFault('contact-kind')
        with self._lock:
            self._current(self._generation)
            self.tutoring.cancel()
            if self._turn_cancel is not None:self._turn_cancel.set()
            if self._projection_cancel is not None:self._projection_cancel.set()
            self._generation+=1
            self._prepared.clear();self._candidate_result=self._projection_result=None
            try:
                chosen=None
                if kind=='canvas-roster':
                    chosen=self._course_current()
                    if not self._roster_review or self._roster_review[0]!=identity or self._roster_review[2]!=self._course_choice[0]:raise RuntimeFault('course-stale')
                else:self._drop_course()
                receipt=self._store(kind).receipt(identity)
                if not receipt['eligible']:raise RuntimeFault('attachment-excluded')
                if receipt['kind']!=kind:raise RuntimeFault('contact-kind')
                snapshot=self.answers.broker.source_snapshot(receipt['source_id'])
                if snapshot.revision!={'text':'selected-text-v1','message':'selected-gmail-message-v1','canvas-roster':'selected-canvas-roster-v1'}[kind]:raise RuntimeFault('contact-kind')
                if chosen is not None and self._canvas_key(snapshot)!=self._roster_review[1]:raise RuntimeFault('course-stale')
                result=operation(receipt['source_id'])
                source=result['source']
                if (source['source_id'],source['revision'],source['sha256'],source['grant_generation'],source['store_epoch'])!=(snapshot.source_id,snapshot.revision,snapshot.sha256,snapshot.generation,snapshot.store_epoch) or source['sha256']!=receipt['sha256']:
                    raise RuntimeFault('contact-stale')
                if chosen is None:self.answers.broker.validate_source_snapshot(snapshot)
                else:self.answers.broker.validate_source_pair(chosen[0],snapshot)
                self.contacts.verify(result.get('review_id',result.get('binding_id')),receipt['source_id'])
                if chosen is not None:
                    return dict(result,attachment=receipt,course_choice_id=self._course_choice[0],
                                chosen_course=chosen[2],course_source=self._canvas_envelope(chosen[0]))
                return dict(result,attachment=receipt)
            except Exception:
                self.contacts.cancel()
                self._drop_course()
                raise

    def _store(self, kind):
        if kind=='text':return self.store
        if kind=='calendar':return self.calendars
        if kind=='message':return self.messages
        if kind=='canvas':return self.canvas
        if kind=='canvas-courses':return self.canvas_courses
        if kind=='canvas-roster':return self.canvas_rosters
        raise RuntimeFault('attachment-kind')

    def _begin_course_step(self):
        self.tutoring.cancel()
        if self._turn_cancel is not None:self._turn_cancel.set()
        if self._projection_cancel is not None:self._projection_cancel.set()
        self._generation+=1
        self._prepared.clear();self._candidate_result=self._projection_result=None

    @staticmethod
    def _canvas_envelope(s):
        return dict(source_id=s.source_id,revision=s.revision,sha256=s.sha256,
                    grant_generation=s.generation,store_epoch=s.store_epoch)

    @staticmethod
    def _canvas_key(s):
        return (s.source_id,s.revision,s.sha256,s.generation,s.store_epoch)

    def _canvas_source(self,identity,kind):
        receipt=self._store(kind).receipt(identity)
        if not receipt['eligible']:raise RuntimeFault('attachment-excluded')
        snapshot=self.answers.broker.source_snapshot(receipt['source_id'])
        if snapshot.revision!='selected-'+kind+'-v1' or snapshot.sha256!=receipt['sha256']:
            raise RuntimeFault('course-stale')
        return snapshot,receipt

    def _course_current(self):
        # Called only under the parent lock. Cache witnesses, never source bytes.
        from .canvas_instructors import canvas_course_claims
        from .contact_drafts import _proof
        saved=self._course_choice
        if saved is None:raise RuntimeFault('course-choice-required')
        snapshot,receipt=self._canvas_source(saved[1],'canvas-courses')
        parsed=canvas_course_claims(snapshot.content)
        if (self._canvas_key(snapshot)!=saved[2] or parsed.get('status')!='canvas-course-claims'
                or saved[3]>=len(parsed['courses']) or _proof(parsed['courses'][saved[3]])!=saved[4]):
            raise RuntimeFault('course-stale')
        self.answers.broker.validate_source_snapshot(snapshot)
        return snapshot,receipt,parsed['courses'][saved[3]]

    def course_preview(self,identity):
        from .canvas_instructors import canvas_course_claims
        from .contact_drafts import _proof
        with self._lock:
            self._current(self._generation);self._begin_course_step();self.contacts.cancel();self._drop_course()
            snapshot,receipt=self._canvas_source(identity,'canvas-courses')
            parsed=canvas_course_claims(snapshot.content)
            if parsed.get('status')!='canvas-course-claims':raise RuntimeFault('course-resource')
            self.answers.broker.validate_source_snapshot(snapshot)
            review=str(uuid.uuid4())
            self._course_review=(review,identity,self._canvas_key(snapshot),tuple(_proof(r) for r in parsed['courses']))
            return dict(parsed,review_id=review,attachment=receipt,source=self._canvas_envelope(snapshot))

    def course_choose(self,identity,review_id,index,human_selected):
        from .canvas_instructors import canvas_course_claims
        from .contact_drafts import _proof
        if type(index) is not int or not 0<=index<128 or human_selected is not True:raise RuntimeFault('course-choice')
        with self._lock:
            self._current(self._generation);self._begin_course_step();saved=self._course_review
            if not saved or saved[:2]!=(review_id,identity):raise RuntimeFault('course-stale')
            snapshot,receipt=self._canvas_source(identity,'canvas-courses')
            parsed=canvas_course_claims(snapshot.content)
            if (self._canvas_key(snapshot)!=saved[2] or parsed.get('status')!='canvas-course-claims'
                    or index>=len(saved[3]) or index>=len(parsed['courses'])
                    or _proof(parsed['courses'][index])!=saved[3][index]):raise RuntimeFault('course-stale')
            self.answers.broker.validate_source_snapshot(snapshot)
            self.contacts.cancel();self._roster_review=None;self._course_review=None
            choice=str(uuid.uuid4());row=parsed['courses'][index]
            self._course_choice=(choice,identity,saved[2],index,saved[3][index],row['course_id'])
            return dict(status='course-chosen',choice_id=choice,course=row,attachment=receipt,source=self._canvas_envelope(snapshot),
                        contact_verified=False,send_capable=False,schedule_eligible=False,effects=[],unresolved=parsed['unresolved'])

    def instructor_preview(self,identity,choice_id):
        from .canvas_instructors import canvas_roster_claims
        with self._lock:
            self._current(self._generation);self._begin_course_step();self.contacts.cancel();self._roster_review=None
            chosen=self._course_current()
            if choice_id!=self._course_choice[0]:raise RuntimeFault('course-stale')
            snapshot,receipt=self._canvas_source(identity,'canvas-roster')
            parsed=canvas_roster_claims(snapshot.content)
            if parsed.get('status')!='canvas-roster-claims' or parsed['claims']['course_id']!=chosen[2]['course_id']:
                raise RuntimeFault('course-roster-mismatch')
            self.answers.broker.validate_source_pair(chosen[0],snapshot)
            self._roster_review=(identity,self._canvas_key(snapshot),choice_id)
            return dict(parsed,choice_id=choice_id,chosen_course=chosen[2],attachment=receipt,
                        source=self._canvas_envelope(snapshot),course_source=self._canvas_envelope(chosen[0]))

    def canvas_preview(self, identity):
        """Read acknowledged metadata and exact fields, with no model/admission."""
        from .canvas_assignment import decode_canvas_assignment
        from .canvas_citation import canvas_field_evidence
        from .canvas_review_evidence import build_canvas_review_evidence
        with self._lock:
            self._current(self._generation)
            self._candidate_result=None;self._projection_result=None
            if self._projection_cancel is not None:self._projection_cancel.set()
        def read(source_id):
            snapshot=self.answers.broker.source_snapshot(source_id)
            result=decode_canvas_assignment(snapshot.content)
            if result.get('status')!='canvas-assignment-snapshot':raise RuntimeFault('canvas-resource')
            if result['resource_sha256']!=snapshot.sha256:raise RuntimeFault('canvas-hash')
            evidence={}
            for pointer in result['fields']:
                field=canvas_field_evidence(snapshot,pointer)
                if field.get('status')!='canvas-field-evidence' or field['field']!=result['fields'][pointer]:
                    raise RuntimeFault('canvas-field-evidence')
                evidence[pointer]=field['citation']
            bundle=build_canvas_review_evidence(snapshot)
            if bundle.get('status')!='canvas-review-evidence':raise RuntimeFault('canvas-field-evidence')
            if bundle['evidence']['fields']!=result['fields'] or bundle['evidence']['citations']!=evidence:
                raise RuntimeFault('canvas-field-evidence')
            return dict(result,field_citations=evidence,review_evidence=bundle['evidence'],
                source=dict(source_id=snapshot.source_id,revision=snapshot.revision,
                    sha256=snapshot.sha256,grant_generation=snapshot.generation,store_epoch=snapshot.store_epoch))
        return self._read(identity,read,kind='canvas')

    def message_preview(self, identity, generation=None):
        """Decode supplied snapshot locally, without model, review cache or writes."""
        from .gmail_message import decode_gmail_message
        with self._lock:
            self._current(self._generation)
            self._candidate_result=None;self._projection_result=None
            if self._projection_cancel is not None:self._projection_cancel.set()
        def read(source_id):
            snapshot=self.answers.broker.source_snapshot(source_id)
            result=decode_gmail_message(snapshot.content)
            if result["resource_sha256"]!=snapshot.sha256:raise RuntimeFault("message-hash")
            return dict(result,authority="supplied-message-claims-only",schedule_eligible=False,
                source=dict(source_id=snapshot.source_id,revision=snapshot.revision,
                    sha256=snapshot.sha256,grant_generation=snapshot.generation))
        return self._read(identity,read,kind="message",generation=generation)

    def candidates(self, identity, kind="text", generation=None):
        if kind not in ("text","calendar","message"):raise RuntimeFault("attachment-kind")
        reader={"text":self.obligations.extract,"calendar":self._calendar_candidates,"message":self._message_candidates}[kind]
        return self._read(identity, reader, cache=True, kind=kind, generation=generation)

    def _message_candidates(self, source_id):
        from .message_evidence_selection import MessageEvidenceSelection
        from .message_obligations import MessageObligations
        try:
            result=MessageEvidenceSelection(self.answers.broker,self.answers.runtime).extract(source_id)
        except RuntimeFault as error:
            # A pre-inference size refusal is the only fallback. Never retry a
            # failed model selection or relax an invalid citation into success.
            if str(error) != 'selection-whole-part-too-large':raise
            result=MessageObligations(self.answers.broker,self.answers.runtime).extract(source_id)
            result=dict(result,selection_profile='gmail-model-quoted-span-v1')
        # Model labels are inspectable suggestions, never human planning roles.
        rows=[dict(row,suggested_role=row['role'],role=None) for row in result['candidates']]
        return dict(result,candidates=rows)

    def projection(self, identity, start, end):
        """Derived preview and separate volatile occurrence review handles; no admission."""
        from .calendar_projection import project_calendar, ProjectionError
        with self._lock:
            self._current(self._generation)
            generation=self._generation
            if self._projection_cancel is not None:self._projection_cancel.set()
            cancel=threading.Event()
            self._projection_cancel=cancel
            self._candidate_result=None;self._projection_result=None
        candidate_box={}
        def read(source_id):
            snapshot=self.answers.broker.source_snapshot(source_id)
            try:result=project_calendar(snapshot.content,start,end,cancel)
            except ProjectionError as error:raise RuntimeFault('calendar-projection-'+error.reason) from None
            if result['input_hash']!=snapshot.sha256:raise RuntimeFault('calendar-projection-output')
            from .projection_candidates import projection_candidates,ProjectionCandidateError
            try:candidate_box.update(batch=projection_candidates(result,snapshot.content,snapshot),preview=copy.deepcopy(result),snapshot=snapshot)
            except ProjectionCandidateError as error:candidate_box['reason']=error.reason
            return dict(result,projection_id=str(uuid.uuid4()),
                authority='read-only-derived-calendar',coverage='windowed-narrow-profile',
                admission='unavailable; no reviewed planning input created',
                engine_profile='calendar-projection-v1/icalendar-7.3.0/recurring-3.8.2/tzdata-2026.5',
                source=dict(source_id=snapshot.source_id,revision=snapshot.revision,
                    sha256=snapshot.sha256,grant_generation=snapshot.generation))
        try:
            result=self._read(identity,read,kind='calendar')
            with self._lock:
                self._current(generation)
                if self._projection_cancel is not cancel or cancel.is_set():raise RuntimeFault('attachment-canceled')
                if 'batch' in candidate_box:
                    batch_id=str(uuid.uuid4())
                    self._projection_result=(identity,batch_id,copy.deepcopy(candidate_box))
                    result.update(projection_batch_id=batch_id,review_candidates=[dict(instance_id=row['instance_id'],title=None,derived=row['derived']) for row in candidate_box['batch']['candidates']],admission='one instance at a time; explicit human review and confirmation required')
                else:result.update(admission_reason=candidate_box.get('reason','profile'),review_candidates=[])
            return result
        finally:
            with self._lock:
                if self._projection_cancel is cancel:self._projection_cancel=None

    def selected_projection_candidate(self,identity,batch,instance_id):
        from .projection_review import validate,ENGINE_PROFILE
        with self._lock:
            self._current(self._generation)
            saved=self._projection_result
            if (type(instance_id) is not str or not saved or saved[:2]!=(identity,batch)):
                raise RuntimeFault('review-projection-stale')
            data=saved[2]
            receipt=self.calendars.receipt(identity)
            if not receipt['eligible']:raise RuntimeFault('attachment-excluded')
            snapshot=self.answers.broker.source_snapshot(receipt['source_id'])
            if snapshot!=data['snapshot']:raise RuntimeFault('review-source-stale')
            matches=[row for row in data['batch']['candidates'] if row['instance_id']==instance_id]
            if len(matches)!=1:raise RuntimeFault('review-projection-instance')
            row=copy.deepcopy(matches[0])
            context=dict(kind='calendar-instance-v1',instance_id=instance_id,engine_profile=ENGINE_PROFILE,preview=copy.deepcopy(data['preview']))
            validate(snapshot,context,row['citation'],row['quote'])
            # A projection preview supplies no source-bound title.
            title=None
            return dict(row,title=title,role=None,projection=context),snapshot

    def _calendar_candidates(self, source_id):
        from .calendar_candidates import ics_candidates
        snapshot=self.store.broker.source_snapshot(source_id)
        result=ics_candidates(snapshot.content)
        if result['status']!='calendar-candidates':raise RuntimeFault('calendar-source-refused')
        rows=[]
        for item in result['candidates']:
            summary=item['semantic']['summary']
            if summary is not None and (not summary.strip() or len(summary.encode('utf-8'))>160):summary=None
            rows.append(dict(item,title=summary,role=None,time_text=None,state='candidate',
                citation=dict(source_id=snapshot.source_id,revision=snapshot.revision,
                    sha256=snapshot.sha256,grant_generation=snapshot.generation,
                    start=item['start'],end=item['end'],offset_basis='utf8-bytes')))
        return dict(result,candidates=rows,authority='calendar-subset-only',
            evidence_status='bounded parsed calendar fields; no role, applicability, signup or account truth',
            coverage_scope='supported nonrecurring UTC/DATE subset only; not calendar sync')

    def canvas_review_candidates(self, identity):
        """Host-only metadata candidate; no inference or inferred human fields."""
        from .canvas_review_evidence import build_canvas_review_evidence
        def read(source_id):
            snapshot=self.answers.broker.source_snapshot(source_id)
            result=build_canvas_review_evidence(snapshot)
            if result.get('status')!='canvas-review-evidence':raise RuntimeFault('canvas-field-evidence')
            evidence=result['evidence'];name=evidence['fields']['/name']['value']
            return {'status':'canvas-review-candidates','candidates':[dict(title=name,role='assignment-due',
                quote=name,citation=evidence['citations']['/name'],canvas=evidence)]}
        return self._read(identity,read,cache=True,kind='canvas')

    def links(self, identity, kind, generation=None):
        if kind not in ('text','message'):raise RuntimeFault('links-source-profile')
        from .source_links import source_links
        def read(source_id):
            return source_links(self.answers.broker.source_snapshot(source_id))
        return self._read(identity,read,kind=kind,generation=generation)

    def sitting(self, identity, generation=None, cancel=None):
        from .sitting_evidence import SittingEvidence
        return self._read(identity,lambda source_id:SittingEvidence(
            self.answers.broker,self.answers.runtime).classify(source_id,cancel),kind='message',generation=generation)

    def message_turn(self, identity, text):
        """One host-bound read turn; model names never carry a source or grant."""
        from .chat_intent_selector import ChatIntentSelector, SelectorRefused
        from .message_answers import MessageAnswers, _question
        text=_question(text)  # Same 512-byte question bound, before selection.
        with self._lock:
            self.tutoring.cancel()
            self.contacts.cancel()
            self._drop_course()
            self._current(self._generation)
            if self._turn_cancel is not None:self._turn_cancel.set()
            if self._projection_cancel is not None:self._projection_cancel.set()
            self._generation+=1
            generation=self._generation
            event=self._turn_cancel=threading.Event()
            self._prepared.clear()
            self._candidate_result=None;self._projection_result=None
        def read(source_id):
            snapshot=self.answers.broker.source_snapshot(source_id)
            reason=None
            try:
                intent=ChatIntentSelector(self.answers.runtime).select(text,'message',event)
            except SelectorRefused as error:
                reason='selector-'+error.reason
            # Never recapture a new turn generation or source between stages.
            self.answers.broker.validate_source_snapshot(snapshot)
            with self._lock:self._current(generation)
            if event.is_set() or self._turn_cancel is not event:raise RuntimeFault('attachment-canceled')
            if reason is not None:raise RuntimeFault(reason) from None
            if intent is None:
                return dict(status='turn-none',intent=None,effects=[])
            handlers={
                'source.preview':lambda:self.message_preview(identity,generation),
                'source.candidates':lambda:self.candidates(identity,'message',generation),
                'source.links':lambda:self.links(identity,'message',generation),
                'message.sitting':lambda:self.sitting(identity,generation,event),
                'message.answer':lambda:MessageAnswers(self.answers.broker,self.answers.runtime).answer(source_id,text,event),
            }
            handler=handlers.get(intent.name)
            if handler is None:
                return dict(status='turn-unrouted',intent=intent.name,effects=[])
            return dict(handler(),turn=dict(intent=intent.name,selected_by='local model, unverified'))
        return self._read(identity,read,kind='message',generation=generation)

    def selected_candidate(self, identity, batch, index):
        from .reviewed_obligations import validate_citation
        with self._lock:
            self._current(self._generation)
            cached=self._candidate_result
            if (type(index) is not int or not cached or cached[0]!=identity or cached[1]!=batch
                    or not 0<=index<len(cached[2])):
                raise RuntimeFault("review-candidate-stale")
            receipt=self._store(cached[3]).receipt(identity)
            if not receipt["eligible"]:raise RuntimeFault("attachment-excluded")
            row=copy.deepcopy(cached[2][index])
            snapshot=self.answers.broker.source_snapshot(receipt["source_id"])
            if cached[3]=='canvas':
                from .canvas_review import validate
                _,_,quote,citation=validate(snapshot,row['canvas'])
                if row['quote']!=quote or row['citation']!=citation:raise RuntimeFault('canvas-field-evidence')
            else:validate_citation(snapshot,row["citation"],row["quote"])
            return row,snapshot

    def _read(self, identity, reader, cache=False, kind="text", generation=None, expected_sha256=None):
        with self._lock:
            if generation is None:generation=self._generation
            self._current(generation)
            self._drop_course()
            if cache:
                self._candidate_result=None;self._projection_result=None
                if self._projection_cancel is not None:self._projection_cancel.set()
        receipt=self._store(kind).receipt(identity)
        if not receipt['eligible']:raise RuntimeFault('attachment-excluded')
        if expected_sha256 is not None and receipt['sha256'] != expected_sha256:
            raise RuntimeFault('attachment-text-changed')
        snapshot=self.answers.broker.source_snapshot(receipt['source_id'])
        try:
            result=reader(receipt['source_id'])
        except Exception:
            self.answers.broker.validate_source_snapshot(snapshot)
            with self._lock:self._current(generation)
            raise
        self.answers.broker.validate_source_snapshot(snapshot)
        with self._lock:
            self._current(generation)
            if cache:
                batch=str(uuid.uuid4())
                self._candidate_result=(identity,batch,copy.deepcopy(result["candidates"]),kind)
                result={**result,"batch_id":batch}
        return {**result,'attachment':receipt}
