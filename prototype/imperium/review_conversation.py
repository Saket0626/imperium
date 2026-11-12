"""Host-owned typed review drafts. A preview is not an admission or an action.

Human decisions are parsed without a model. All mutable state is volatile;
confirmed rows use the existing current-source transaction and UUID replay key.
This is cooperating local UI/session coordination, not identity authentication.
"""
import copy
import threading
import uuid

from .reviewed_inputs import validate_human, ReviewInputFault
from .reviewed_obligations import ReviewedObligations
from .runtime import RuntimeFault

_QUESTIONS={
 'title':'What title should I use? You can say “use suggested title and role” to accept the labels shown with this quote.',
 'role':'Is this an assignment, exam, fixed event (class or meeting), registration deadline, reply you owe, response you’re awaiting, or other action?',
 'applicability':'Does this apply to you? Reply applies, conditional, unknown, or no to discard this review.',
 'signup':'Does it require signup? Reply not required, pending, or unknown. This does not verify registration.',
 'time_form':'Do you have an exact time, a date only, or an unresolved time? Reply exact time, date only, or unresolved.',
 'date':'What is the date, including the year? Use YYYY-MM-DD. Date-only items remain outside timed scheduling.',
 'start':'When does this event start? Include the full date and UTC offset, for example 2030-12-03T09:00:00-06:00.',
 'end':'When does this event end? Include the full date and UTC offset.',
 'earliest':'When can you start this work? Include the full date and UTC offset.',
 'deadline':'What is the deadline? Include the full date and UTC offset, or reply unknown.',
 'minutes':'How many minutes of work should I plan? Reply a whole number, or unknown.',
 'confirmation':'Review the quote and planning details below. Say “confirm review” to save, or “cancel review”. Nothing has been saved yet.'}


def _defaults():
 return dict(title=None,role=None,qualifier=None,applicability='unknown',signup='unknown',
  time_form='unresolved',date=None,start=None,end=None,earliest=None,deadline=None,
  minutes=None,priority=1,state='open',work_key=None)


class ReviewConversation:
 def __init__(self,uploads):
  self.uploads=uploads
  self.broker=uploads.store.broker
  self._lock=threading.Lock()
  self._closed=False
  self._draft=None
  self._admitted={}

 def cancel(self,close=False):
  with self._lock:
   self._closed=self._closed or close
   self._draft=None
   if close:self._admitted={}
   return {'status':'review-canceled','written':False,'retention':'admitted rows are unchanged'}

 def cancel_draft(self,identity,version):
  with self._lock:
   if (type(identity) is str and type(version) is int and self._draft
       and self._draft["id"]==identity and self._draft["version"]==version):
    self._draft=None
   return {"status":"review-canceled","written":False,"retention":"admitted rows are unchanged"}

 def open(self,attachment_id,batch,index):
  return self._open(attachment_id,batch,index,'candidate')

 def open_projection(self,attachment_id,batch,instance_id):
  return self._open(attachment_id,batch,instance_id,'projection')

 def open_canvas(self,attachment_id):
  batch=self.uploads.canvas_review_candidates(attachment_id)
  return self._open(attachment_id,batch['batch_id'],0,'canvas')

 def _select(self,attachment_id,batch,index,kind):
  if kind=='projection':return self.uploads.selected_projection_candidate(attachment_id,batch,index)
  return self.uploads.selected_candidate(attachment_id,batch,index)

 def _open(self,attachment_id,batch,index,kind):
  with self._lock:
   if self._closed:raise RuntimeFault('review-closed')
   row,snapshot=self._select(attachment_id,batch,index,kind)
   self._admitted={key:value for key,value in self._admitted.items() if key[:2]==(attachment_id,batch)}
   key=(attachment_id,batch,index)
   saved=self._admitted.get(key)
   if saved:
    read=ReviewedObligations(self.broker).read([saved['receipt']['id']])
    if (read['rows'] and read['rows'][0]['human']==saved['human']
        and read['rows'][0]['quote']==saved['row']['quote']
        and read['rows'][0]['citation']==saved['row']['citation']):
     self._draft=copy.deepcopy(saved)
     self._draft['receipt']['idempotent']=True
     result=self._render(self._draft)
     result['reused']=True
     result['question']='This candidate already has a saved review. No duplicate was created.'
     return result
    del self._admitted[key]
   self._draft={'id':str(uuid.uuid4()),'version':0,'attachment_id':attachment_id,
    'batch':batch,'index':index,'kind':kind,'row':row,'snapshot':snapshot,'human':_defaults(),
    'provided':set(),'preview_version':None,'receipt':None}
   return self._render(self._draft)

 def _current(self,identity,version):
  if self._closed:raise RuntimeFault('review-closed')
  draft=self._draft
  if (not draft or type(identity) is not str or draft['id']!=identity
      or type(version) is not int or draft['version']!=version):
   raise RuntimeFault('review-draft-stale')
  row,snapshot=self._select(draft['attachment_id'],draft['batch'],draft['index'],draft['kind'])
  if row!=draft['row'] or snapshot!=draft['snapshot']:
   raise RuntimeFault('review-source-stale')
  return draft

 def _missing(self,draft):
  human,provided=draft['human'],draft['provided']
  fields=['title','role','applicability','signup','time_form']
  form=human['time_form']
  if form=='date':fields+=['date']
  elif form=='instant':
   fields+=['start','end'] if human['role'] in ('exam-sitting','fixed-event') else ['earliest','deadline','minutes']
  return [key for key in fields if key not in provided]

 def _render(self,draft,preview=False):
  missing=self._missing(draft)
  normalized=None
  if not missing:
   normalized=validate_human(draft['row']['quote'],draft['human'])
   if preview:draft['preview_version']=draft['version']
  field=missing[0] if missing else 'confirmation'
  result={'status':'review-drafting' if missing else 'review-preview',
   'draft_id':draft['id'],'version':draft['version'],'written':False,
   'quote':draft['row']['quote'],'citation':copy.deepcopy(draft['row']['citation']),
   'suggested_labels':{'title':draft['row']['title'],'role':draft['row']['role']},
   'human':copy.deepcopy(draft['human']),'provided':sorted(draft['provided']),
   'host_defaults':['qualifier=None','priority=1','state=open']+(['work_key=None'] if draft['human']['work_key'] is None else []),
   'normalized':normalized,'missing':missing,'next_field':field,'question':_QUESTIONS[field],
   'authority':'human-reviewed planning only; no account fact, verified signup or task execution'}
  if draft['kind']=='projection':
   result['projection']={'instance_id':draft['row']['instance_id'],'derived':copy.deepcopy(draft['row']['derived']),'evidence':copy.deepcopy(draft['row']['evidence'])}
  if draft['kind']=='canvas':
   result['canvas']=copy.deepcopy(draft['row']['canvas'])
  if field=='title' and draft['row']['title'] is None:
   result['question']='What title should I use?'
  elif field=='title' and draft['row']['role'] is None:
   result['question']='What title should I use? You can say “use suggested title and role” to accept the available title. No role was inferred; I will ask for it separately.'
  if draft['receipt']:
   result.update(status='review-admitted',written=True,receipt=copy.deepcopy(draft['receipt']),
    question='Saved as a reviewed planning input. This does not complete or submit the work.')
  return result

 def preview(self,identity,version):
  with self._lock:return self._render(self._current(identity,version),preview=True)

 def message(self,identity,version,text):
  from .review_text import parse,ReviewTextFault
  with self._lock:
   draft=self._current(identity,version)
   missing=self._missing(draft)
   field=missing[0] if missing else 'confirmation'
   try:parsed=parse(text,field)
   except ReviewTextFault as error:raise RuntimeFault('review-text-'+error.reason) from None
   action=parsed['action']
   if action=='cancel':
    self._draft=None
    return {'status':'review-canceled','written':False,'retention':'admitted rows are unchanged'}
   if action=='confirm':return self._confirm(draft)
   if draft['receipt']:raise RuntimeFault('review-already-admitted')
   if action=='preview':return self._render(draft,preview=True)
   changed=copy.deepcopy(draft)
   if action=='accept-labels':
    patch={key:draft['row'][key] for key in ('title','role') if draft['row'][key] is not None}
    if not patch:raise RuntimeFault('review-labels-unavailable')
   elif action=='unresolved':
    patch=dict(time_form='unresolved',date=None,start=None,end=None,earliest=None,deadline=None,minutes=None)
    for key in ('applicability','signup'):
     if key not in draft['provided']:patch[key]='unknown'
   elif action=='patch':patch=parsed['human']
   else:raise RuntimeFault('review-text-action')
   if type(patch) is not dict or not patch or set(patch)-set(_defaults()):
    raise RuntimeFault('review-text-fields')
   role=patch.get('role')
   if role=='response-awaited':
    patch.update(signup='not-required',time_form='unresolved',date=None,start=None,end=None,
                 earliest=None,deadline=None,minutes=None)
   elif role is not None and draft['human']['role']=='response-awaited':
    timing=('signup','time_form','date','start','end','earliest','deadline','minutes')
    changed['human'].update({key:_defaults()[key] for key in timing})
    changed['provided'].difference_update(timing)
   changed['human'].update(patch);changed['provided'].update(patch)
   if draft['kind']=='canvas' and changed['human']['role'] not in (None,'assignment-due'):
    raise RuntimeFault('review-canvas-assignment-role')
   changed['version']+=1;changed['preview_version']=None
   try:result=self._render(changed,preview=True)
   except ReviewInputFault as error:raise RuntimeFault('review-input-'+error.reason) from None
   self._draft=changed
   return result

 def _confirm(self,draft):
  if self._missing(draft) or draft['preview_version']!=draft['version']:
   raise RuntimeFault('review-preview-required')
  # _current already checks source and session; admit rechecks bytes/grant/epoch
  # and writes under the broker's owned transaction. No nested broker ownership.
  store=ReviewedObligations(self.broker)
  if draft['kind']=='canvas':receipt=store.admit_canvas(draft['id'],draft['row']['canvas'],draft['human'])
  else:receipt=store.admit(draft['id'],draft['row']['citation'],draft['row']['quote'],draft['human'],projection=draft['row'].get('projection'))
  draft['receipt']=receipt
  self._admitted[(draft['attachment_id'],draft['batch'],draft['index'])]=copy.deepcopy(draft)
  return self._render(draft)
