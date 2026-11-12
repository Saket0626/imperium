"""Volatile, current-source contact selection and USER-written local draft only.

Lock order parent session -> this RLock -> broker. No parent method may be called
from a broker callback. No clock, model, provider draft write or sending exists.
Only ids/source keys/indexes are cached, not addresses, bodies or source copies.
"""
from dataclasses import dataclass
import hashlib
import json
import threading
import uuid
from .runtime import RuntimeFault
from .source_contacts import source_contacts

_REASONS=frozenset({'contacts-count-bound','contacts-message-coverage','contacts-bounds','contacts-profile',
                    'contacts-text','contacts-encoding'})


def _key(s):return (s.source_id,s.revision,s.sha256,s.generation,s.store_epoch)

def _proof(row):return hashlib.sha256(json.dumps(row,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode('utf-8')).hexdigest()

def _source(value):
    if type(value) is not str or not 1<=len(value)<=80 or '\x00' in value:raise RuntimeFault('contact-source')
    return value

def _identity(value):
    valid=False
    if type(value) is str and len(value)==36:
        try:valid=str(uuid.UUID(value))==value
        except ValueError:pass
    if not valid:raise RuntimeFault('contact-id')
    return value


def _body(value):
    good=False
    if type(value) is str and value.strip() and len(value)<=2048 and not any(ord(c)<32 and c not in '\n\t' or ord(c)==127 for c in value):
        try:good=len(value.encode('utf-8'))<=2048
        except UnicodeError:pass
    if not good:raise RuntimeFault('contact-body')
    return value


@dataclass(frozen=True)
class _Ref:
    identity:str
    key:tuple
    index:int=None
    proof:object=None


class ContactDraftSession:
    def __init__(self,broker):
        self.broker=broker
        self._lock=threading.RLock()
        self._generation=0
        self._closed=False
        self._reading=False
        self._review=self._binding=None

    def _current(self,generation=None):
        if self._closed:raise RuntimeFault('contact-closed')
        if generation is not None and generation!=self._generation:raise RuntimeFault('contact-canceled')
        if generation is None and self._reading:raise RuntimeFault('contact-busy')

    def _drop(self):
        self._generation+=1
        self._review=self._binding=None

    def cancel(self,close=False):
        if type(close) is not bool:raise RuntimeFault('contact-close')
        with self._lock:
            self._drop();self._closed=self._closed or close

    def close(self):self.cancel(close=True)

    def _load(self,source_id,expected=None):
        generation=self._generation
        failed=False;reason='contact-source';snapshot=packet=None
        self._reading=True
        try:
            snapshot=self.broker.source_snapshot(source_id)
            self._current(generation)
            packet=source_contacts(snapshot)
            self._current(generation)
            self.broker.validate_source_snapshot(snapshot)
        except Exception as error:
            failed=True
            if type(error) is RuntimeFault and len(error.args)==1 and type(error.args[0]) is str and error.args[0] in _REASONS:reason=error.args[0]
        finally:self._reading=False
        self._current(generation)
        if failed:
            self._drop()
            raise RuntimeFault(reason)
        if expected is not None and _key(snapshot)!=expected:
            self._drop()
            raise RuntimeFault('contact-stale')
        return snapshot,packet

    def preview(self,source_id):
        source_id=_source(source_id)
        with self._lock:
            self._current();self._drop()
            s,packet=self._load(source_id)
            self._review=_Ref(str(uuid.uuid4()),_key(s),proof=tuple(_proof(row) for row in packet['candidates']))
            return dict(packet,review_id=self._review.identity,schedule_eligible=False,time=None,account_write=False,
                        retention='one volatile source-bound review; original selected source may remain stored')

    def bind(self,review_id,source_id,index,human_selected,acknowledged):
        review_id=_identity(review_id);source_id=_source(source_id)
        if type(index) is not int or not 0<=index<10:raise RuntimeFault('contact-index')
        if human_selected is not True or acknowledged is not True:raise RuntimeFault('contact-confirm')
        with self._lock:
            self._current();r=self._review
            if r is None or r.identity!=review_id or r.key[0]!=source_id:raise RuntimeFault('contact-stale')
            _,packet=self._load(source_id,r.key)
            if index>=len(packet['candidates']):raise RuntimeFault('contact-index')
            proof=_proof(packet['candidates'][index])
            if index>=len(r.proof) or proof!=r.proof[index]:
                self._drop();raise RuntimeFault('contact-stale')
            self._binding=_Ref(str(uuid.uuid4()),r.key,index,proof);self._review=None
            return self._receipt(packet)

    def _receipt(self,packet):
        b=self._binding
        return dict(status='contact-bound',profile='local-contact-binding-v1',binding_id=b.identity,
                    source=packet['source'],candidate=packet['candidates'][b.index],
                    authority='address claim selected from supplied text; instructor identity and deliverability unverified',
                    contact_verified=False,send_capable=False,schedule_eligible=False,time=None,account_write=False,effects=[])

    def resolve(self,binding_id,source_id):
        """Re-derive a bound claim without retaining/synthesizing a body."""
        binding_id=_identity(binding_id);source_id=_source(source_id)
        with self._lock:
            self._current();b=self._binding
            if b is None or b.identity!=binding_id or b.key[0]!=source_id:raise RuntimeFault('contact-stale')
            _,packet=self._load(source_id,b.key)
            if b.index>=len(packet['candidates']) or _proof(packet['candidates'][b.index])!=b.proof:
                self._drop();raise RuntimeFault('contact-stale')
            return self._receipt(packet)

    def draft(self,binding_id,source_id,body):
        binding_id=_identity(binding_id);source_id=_source(source_id);body=_body(body)
        with self._lock:
            self._current();b=self._binding
            if b is None or b.identity!=binding_id or b.key[0]!=source_id:raise RuntimeFault('contact-stale')
            _,packet=self._load(source_id,b.key)
            if b.index>=len(packet['candidates']) or _proof(packet['candidates'][b.index])!=b.proof:
                self._drop();raise RuntimeFault('contact-stale')
            row=packet['candidates'][b.index]
            return dict(status='local-draft',profile='local-user-text-draft-v1',binding_id=b.identity,
                        source=packet['source'],candidate=row,to_claim=row['address_claim'],subject=None,body=body,
                        body_origin='exact user-supplied text; no model or tutor context',
                        authority='UNVERIFIED local text only; not saved to an account and not sent',
                        contact_verified=False,send_capable=False,schedule_eligible=False,time=None,account_write=False,effects=[])

    def verify(self,identity,source_id):
        """Parent checks after its final broker validation; no callbacks here."""
        identity=_identity(identity);source_id=_source(source_id)
        with self._lock:
            self._current()
            if not any(r and r.identity==identity and r.key[0]==source_id for r in (self._review,self._binding)):
                raise RuntimeFault('contact-stale')
