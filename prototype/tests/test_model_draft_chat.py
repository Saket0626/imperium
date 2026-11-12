"""Closed HTTP and threaded session model wording with independent recipient sources."""
import json
import tempfile
import threading
import unittest
from unittest.mock import Mock
from imperium.broker import Broker, Rejected
from imperium.selected_uploads import UploadSession
from imperium.local_model import FixtureCompletion
from imperium.runtime import RuntimeFault
from tests import test_web_chat as helpers

VALUE={'answer':'For the fictional one-day exercise, I calculate240 minus134 =106. Could you clarify the reasoning?', 'evidence_ids':['u0'],'limit_ids':['u1']}
def completion(value=VALUE):return FixtureCompletion(json.dumps(value),.1)
SOURCE='SIMULATED exercise240 minus134.\nOne fictional day only.\n'
CONTACT='Literal unverified instructor claim:\nprof@example.com\n'

def admit(session, n, text):return session.store.admit('00000000-0000-4000-8000-%012d'%n,'Synthetic.txt',[text],True,True)
def binding(session,r,kind='text'):
    p=session.contact_preview(r['id'],kind)
    return session.contact_bind(r['id'],kind,p['review_id'],0,True,True)

class ModelDraftHTTPTests(unittest.TestCase):
    setUp=helpers.ChatHTTPTests.setUp
    tearDown=helpers.ChatHTTPTests.tearDown
    post=helpers.ChatHTTPTests.post
    def setup_flow(self):
        w=admit(self.server.uploads,1,SOURCE);r=admit(self.server.uploads,2,CONTACT);b=binding(self.server.uploads,r)
        self.predictor.complete=Mock(return_value=completion())
        q={'cmd':'local-model-draft','wording_id':w['id'],'recipient_id':r['id'],'recipient_kind':'text','binding_id':b['binding_id'],'purpose':'Compose a question about this exercise.'}
        return w,r,b,q
    def test_closed_distinct_sources_one_call_and_no_actions(self):
        w,r,b,q=self.setup_flow()
        for extra in [dict(to='injected@example.com'),dict(source_id=w['source_id']),dict(subject='Injected')]:
            self.assertEqual(self.post(dict(q,**extra))[0],400)
        self.assertEqual(self.post(q,token='wrong')[0],403)
        out=self.post(q)[1]
        self.assertEqual(out['status'],'local-model-draft');self.assertEqual(out['attachment']['id'],w['id'])
        self.assertEqual(out['recipient']['attachment']['id'],r['id']);self.assertEqual(out['recipient']['candidate']['quote'],'prof@example.com')
        self.assertEqual(out['wording']['body'],VALUE['answer']);self.assertIsNone(out['wording']['to']);self.assertIsNone(out['time'])
        self.assertFalse(out['send_capable']);self.assertEqual(out['effects'],[])
        self.assertEqual(self.predictor.complete.call_count,1);self.assertEqual(self.predictor.complete.call_args.kwargs,{'max_tokens':512})
        payload=json.loads(self.predictor.complete.call_args.args[0].split('\n',1)[1]);self.assertEqual(''.join(x['text'] for x in payload['units']),SOURCE)
        self.assertNotIn('prof@example.com',self.predictor.complete.call_args.args[0]);self.assertEqual(self.server.broker.effects(),[])
        self.assertEqual(self.server.companion._history,[])
    def test_null_format_refusal_and_failed_request_no_plainbody_fallback(self):
        for value in [dict(answer=None,evidence_ids=[],limit_ids=[]),dict(VALUE,evidence_ids=['unknown']),dict(VALUE,to='attacker@example.com')]:
            with self.subTest(value=value):
                w,r,b,q=self.setup_flow();self.predictor.complete.return_value=completion(value)
                out=self.post(q)[1]
                if value['answer'] is None:self.assertIsNone(out['wording']['body']);self.assertEqual(out['wording']['status'],'insufficient-evidence')
                else:self.assertEqual(out['status'],'rejected');self.assertNotIn(VALUE['answer'],json.dumps(out))
                self.assertEqual(self.predictor.complete.call_count,1)
    def test_recipient_message_body_separate_from_wording_source(self):
        from tests.test_source_links import snapshot
        w=admit(self.server.uploads,1,SOURCE)
        r=self.server.uploads.messages.admit('00000000-0000-4000-8000-000000000002','Synthetic.json',[snapshot(CONTACT,True).content.decode()],True,True)
        b=binding(self.server.uploads,r,'message');self.predictor.complete=Mock(return_value=completion())
        out=self.post({'cmd':'local-model-draft','wording_id':w['id'],'recipient_id':r['id'],'recipient_kind':'message','binding_id':b['binding_id'],'purpose':'Compose the exercise question.'})[1]
        self.assertEqual(out['status'],'local-model-draft');self.assertEqual(out['recipient']['candidate']['citation']['basis'],'gmail-decoded-part-v1')
        self.assertFalse(out['contact_verified']);self.assertEqual(self.predictor.complete.call_count,1)

class ModelDraftRaceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.b=Broker(self.tmp.name);self.runtime=Mock(return_value=None);self.s=UploadSession(self.b,self.runtime)
    def flow(self,n):
        w=admit(self.s,n,SOURCE);r=admit(self.s,n+1,CONTACT);b=binding(self.s,r)
        return w,r,b
    def test_stop_clear_prepare_forget_other_read_and_overlap_discard(self):
        actions=['cancel','close','prepare','forget-wording','forget-recipient','new-preview','new-answer']
        for i,action in enumerate(actions):
            if action=='close':continue  # terminal close is tested last
            w,r,b=self.flow(i*2+1);entered=threading.Event();release=threading.Event();errors=[]
            def held(*a,**k):entered.set();release.wait(3);return completion()
            self.runtime.complete.side_effect=held
            def run():
                try:self.s.model_draft(w['id'],r['id'],'text',b['binding_id'],'Compose the exercise question.')
                except Exception as e:errors.append(e)
            thread=threading.Thread(target=run);thread.start();self.assertTrue(entered.wait(2))
            if action=='cancel':self.s.cancel()
            elif action=='prepare':self.s.prepare('Other.txt')
            elif action.startswith('forget'):self.s.forget(w['id'] if action.endswith('wording') else r['id'])
            elif action=='new-preview':self.s.contact_preview(r['id'],'text')
            elif action=='new-answer':
                self.runtime.complete.side_effect=None;self.runtime.complete.return_value=FixtureCompletion('{"answer":"A","quote":"SIMULATED"}',.1)
                self.s.answer(w['id'],'Other question')
            release.set();thread.join(3);self.assertFalse(thread.is_alive());self.assertEqual(len(errors),1);self.assertIsInstance(errors[0],(RuntimeFault,Rejected))
        self.assertEqual(self.b.effects(),[])
    def test_source_revoke_or_final_component_cancel_prevents_publish(self):
        for i,action in enumerate(['revoke','component-cancel']):
            w,r,b=self.flow(i*2+1)
            def completion_hook(*a,**k):
                if action=='revoke':self.s.store.forget(r['id'])
                else:self.s.contacts.cancel()
                return completion()
            self.runtime.complete.side_effect=completion_hook
            with self.assertRaises((RuntimeFault,Rejected)):self.s.model_draft(w['id'],r['id'],'text',b['binding_id'],'Compose the exercise question.')
        self.assertEqual(self.b.effects(),[])

    def test_final_pair_callback_cancel_and_terminal_close_win(self):
        w,r,b=self.flow(20);self.runtime.complete.return_value=completion()
        original=self.b.validate_source_pair
        def canceled(*a):original(*a);self.s.contacts.cancel()
        self.b.validate_source_pair=canceled
        with self.assertRaisesRegex(RuntimeFault,'contact-stale'):self.s.model_draft(w['id'],r['id'],'text',b['binding_id'],'Compose the exercise question.')
        self.b.validate_source_pair=original
        w,r,b=self.flow(22);entered=threading.Event();release=threading.Event();errors=[]
        def held(*a,**k):entered.set();release.wait(3);return completion()
        self.runtime.complete.side_effect=held
        def run():
            try:self.s.model_draft(w['id'],r['id'],'text',b['binding_id'],'Compose the exercise question.')
            except Exception as e:errors.append(e)
        t=threading.Thread(target=run);t.start();self.assertTrue(entered.wait(2));self.s.close();release.set();t.join(3)
        self.assertFalse(t.is_alive());self.assertEqual(len(errors),1);self.assertIsNone(self.s.contacts._binding)

    def test_wording_result_must_match_parent_snapshot_even_after_aba_restore(self):
        from imperium.broker import database
        import hashlib
        w,r,b=self.flow(30);self.runtime.complete.return_value=completion()
        original=self.s.drafting.draft;snapshot=self.b.source_snapshot(w['source_id'])
        def change(raw):
            with self.b.ownership(),database(self.b.task_path) as db:
                db.execute('UPDATE sources SET content=?,sha256=? WHERE id=?',(raw,hashlib.sha256(raw).hexdigest(),snapshot.source_id))
        def replaced(*a,**k):
            change(b'INTERMEDIATE source not current now.\nIntermediate qualifier.\n')
            result=original(*a,**k);change(snapshot.content);return result
        self.s.drafting.draft=replaced
        with self.assertRaisesRegex(RuntimeFault,'contact-stale'):
            self.s.model_draft(w['id'],r['id'],'text',b['binding_id'],'Compose the exercise question.')
        self.assertEqual(self.b.source_snapshot(snapshot.source_id),snapshot)
        self.assertIsNone(self.s.contacts._binding);self.assertEqual(self.b.effects(),[])

from pathlib import Path
import subprocess
from tests.test_contact_draft_chat import SCRIPT as CONTACT_SCRIPT
SCRIPT=CONTACT_SCRIPT.split(' const p=await page();')[0]+r'''
 const wording={profile:'source-local-draft-wording-v1',status:'local-draft-wording',body:'UNVERIFIED model body <b>literal</b>',to:null,subject:null,time:null,evidence:[{unit_id:'u0',quote:candidate.quote,citation:{...candidate.citation,store_epoch:'epoch'}}],qualifications:[],elapsed_seconds:.1,negative_scope:null,evidence_status:'Unverified',coverage:'Complete units',body_origin:'UNVERIFIED model wording from one complete selected source and user purpose',authority:'UNVERIFIED local wording only; no recipient, date or action authority',account_write:false,send_capable:false,recipient_bound:false,contact_verified:false,schedule_eligible:false,effects:[],history_scope:'No history'};
 const result={profile:'bound-local-model-draft-v1',status:'local-model-draft',attachment:common.attachment,recipient:bound,wording,contact_verified:false,account_write:false,send_capable:false,schedule_eligible:false,time:null,effects:[]};
 async function ready(){const p=await page();await bind(p);p.run('modelState="ready"');return p;}
 async function send(p){p.get('chat-text').value='compose email: Explain the exercise';await p.run('sendChat({preventDefault(){}})');}
 const p=await ready();p.handlers['local-model-draft']=()=>result;await send(p);
 const good=p.get('chat-transcript').textContent,commands=p.calls.map(x=>x.cmd),bindingAfter=p.run('contactBinding');
 const bad=[];
 for(const change of [x=>x.wording.evidence[0].citation.sha256='b'.repeat(64),x=>x.wording.qualifications.push({...x.wording.evidence[0],unit_id:'u1',citation:{...x.wording.evidence[0].citation,store_epoch:'other'}}),x=>x.recipient.candidate.quote='other@example.com',x=>x.wording.send_capable=true,x=>x.wording.to='attacker@example.com',x=>x.recipient.source.store_epoch='other',x=>x.attachment.id='00000000-0000-4000-8000-000000000099']){
  const q=await ready(),v=JSON.parse(JSON.stringify(result));change(v);q.handlers['local-model-draft']=()=>v;await send(q);bad.push({text:q.get('chat-transcript').textContent,binding:q.run('contactBinding')});
 }
 const late=[];
 for(const action of ['clearChat()','stopModel()','forgetAttachment(activeAttachment)','selectAttachment({...activeAttachment,eligible:true})']){
  const q=await ready(),hold=deferred();q.handlers['local-model-draft']=()=>hold.promise;q.get('chat-text').value='compose email: Explain this';const work=q.run('sendChat({preventDefault(){}})');await flush();await q.run(action);hold.resolve(result);await work;late.push({text:q.get('chat-transcript').textContent,binding:q.run('contactBinding')});
 }
 const empty=await ready();empty.get('chat-text').value='compose email:';await empty.run('sendChat({preventDefault(){}})');
 const nul=await ready();nul.handlers['local-model-draft']=()=>({...result,wording:{...wording,status:'insufficient-evidence',body:null,evidence:[],qualifications:[]}});await send(nul);
 process.stdout.write(JSON.stringify({good,commands,bindingAfter,bad,late,empty:empty.calls.map(x=>x.cmd),nullText:nul.get('chat-transcript').textContent,anchors:walk(p.get('chat-transcript')).filter(x=>x.tag==='a').length}));
})().catch(e=>{process.stderr.write(e.stack);process.exitCode=1;});
'''

class ModelDraftDOMTests(unittest.TestCase):
    def test_actual_app_model_body_and_all_witnesses_before_prose(self):
        root=Path(__file__).resolve().parents[1]
        result=subprocess.run(['node','-e',SCRIPT,str(root/'ui/app.js')],text=True,capture_output=True,timeout=20)
        self.assertEqual(result.returncode,0,result.stderr);out=json.loads(result.stdout)
        self.assertIn('UNVERIFIED model body <b>literal</b>',out['good']);self.assertIn('To (unverified source claim): prof@example.com',out['good'])
        self.assertEqual(out['commands'].count('local-model-draft'),1);self.assertNotIn('attachment-answer',out['commands']);self.assertNotIn('model-start',out['commands'])
        self.assertIsNotNone(out['bindingAfter']);self.assertEqual(out['anchors'],0)
        for item in out['bad']+out['late']:
            self.assertNotIn('UNVERIFIED model body',item['text']);self.assertIsNone(item['binding'])
        self.assertNotIn('local-model-draft',out['empty']);self.assertNotIn('attachment-answer',out['empty'])
        self.assertIn('model abstained',out['nullText']);self.assertNotIn('UNVERIFIED model body',out['nullText'])
