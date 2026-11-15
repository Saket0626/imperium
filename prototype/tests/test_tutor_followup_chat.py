"""Real closed HTTP and actual app.js with disposable sources/injected runtime."""
import json
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import Mock
from imperium.broker import Broker
from imperium.selected_uploads import UploadSession
from imperium.tutor_followup import TutorFollowup
from tests.test_source_tutor_chat import SOURCE, completion, GOOD
from tests import test_web_chat as helpers
from tests.test_chat_start import _DRIVER

class FollowupHTTPTests(unittest.TestCase):
    setUp=helpers.ChatHTTPTests.setUp
    tearDown=helpers.ChatHTTPTests.tearDown
    post=helpers.ChatHTTPTests.post
    def admit(self,id='00000000-0000-4000-8000-000000000001'):
        return self.server.uploads.store.admit(id,'Synthetic.txt',SOURCE,True,True)
    def first(self):
        self._count=getattr(self,"_count",0)+1
        r=self.admit("00000000-0000-4000-8000-%012d" % self._count);self.predictor.complete=Mock(return_value=completion())
        out=self.post({'cmd':'attachment-tutor','id':r['id'],'question':'Explain step by step'})[1]
        return r,out['followup']['turn_id']
    def test_closed_route_one_context_and_complete_current_units(self):
        r,t=self.first();body={'cmd':'attachment-tutor-followup','id':r['id'],'turn_id':t,'question':'Explain again'}
        for change in [dict(body,prior='injected'),dict(body,turn_id=True),dict(body,source_key=[])]:self.assertEqual(self.post(change)[0],400)
        self.assertEqual(self.post(body,token='wrong')[0],403)
        out=self.post(body)[1];self.assertTrue(out['previous_turn_used']);self.assertNotEqual(t,out['followup']['turn_id'])
        payload=json.loads(self.predictor.complete.call_args.args[0].split('\n',1)[1])
        self.assertEqual(payload['previous_turn']['unverified_model_answer'],GOOD['answer'])
        self.assertEqual(''.join(u['text'] for u in payload['units']),''.join(SOURCE))
        self.assertEqual(self.predictor.complete.call_count,2);self.assertEqual(self.server.broker.effects(),[])
        self.assertEqual(self.post(body)[1]['status'],'rejected');self.assertEqual(self.predictor.complete.call_count,2)
    def test_source_binding_expiry_null_and_no_automatic_fallback(self):
        r,t=self.first();other=self.admit('00000000-0000-4000-8000-000000000002')
        base={'cmd':'attachment-tutor-followup','turn_id':t,'question':'Explain again'}
        self.assertEqual(self.post(dict(base,id=other['id']))[1]['status'],'rejected')
        self.predictor.complete.return_value=completion({'answer':None,'evidence_ids':[],'limit_ids':[]})
        out=self.post(dict(base,id=r['id']))[1];self.assertIsNone(out['followup']);self.assertTrue(out['previous_turn_used'])
        self.assertEqual(self.predictor.complete.call_count,2)
        self.assertEqual(self.post(dict(base,id=r['id']))[1]['status'],'rejected')
        self.predictor.complete.return_value=completion();now=[self.server.uploads.tutoring._last_clock+1];self.server.uploads.tutoring._clock=lambda:now[0]
        t=self.post({'cmd':'attachment-tutor','id':r['id'],'question':'Explain'})[1]['followup']['turn_id'];now[0]+=300.
        self.assertEqual(self.post(dict(base,id=r['id'],turn_id=t))[1]['reason'],'tutor-followup-expired')
        self.assertEqual(self.predictor.complete.call_count,3)
    def test_stop_clear_forget_prepare_eagerly_discard_held_followup(self):
        for cmd in ['model-stop','chat-clear','attachment-forget','attachment-prepare']:
            r,t=self.first();started=threading.Event();release=threading.Event();out=[]
            def held(*a,**k):started.set();release.wait(4);return completion()
            self.predictor.complete=held
            worker=threading.Thread(target=lambda:out.append(self.post({'cmd':'attachment-tutor-followup','id':r['id'],'turn_id':t,'question':'Explain again'})))
            worker.start()
            try:
                self.assertTrue(started.wait(2));self.post({'cmd':cmd,**({'id':r['id']} if cmd=='attachment-forget' else {'basename':'New.txt'} if cmd=='attachment-prepare' else {})})
            finally:release.set();worker.join(3)
            self.assertFalse(worker.is_alive());self.assertNotEqual(out[0][1]['status'],'source-tutor-explanation')
            self.assertIsNone(self.server.uploads.tutoring._turn)

class FollowupSessionTests(unittest.TestCase):
    def test_atomic_begin_before_registration_gap_and_old_cleanup_preserves_new(self):
        with tempfile.TemporaryDirectory() as d:
            b=Broker(d);r=Mock();r.complete.return_value=completion();s=UploadSession(b,r)
            receipt=s.store.admit('00000000-0000-4000-8000-000000000001','Synthetic.txt',SOURCE,True,True)
            original=s._read;started=threading.Event();release=threading.Event();once=[False];errors=[]
            def delayed(*a,**k):
                if not once[0]:once[0]=True;started.set();release.wait(4)
                return original(*a,**k)
            s._read=delayed
            def old():
                try:s.tutor(receipt['id'],'Explain')
                except Exception as e:errors.append(str(e))
            t=threading.Thread(target=old);t.start()
            try:
                self.assertTrue(started.wait(2));new=s.tutor(receipt['id'],'New explanation');token=new['followup']['turn_id']
            finally:release.set();t.join(3)
            self.assertFalse(t.is_alive());self.assertIn('canceled',errors[0]);r.complete.assert_called_once()
            self.assertEqual(s.tutoring.inspect(token,receipt['source_id'])['turn_id'],token)
            # Prepare preserves other upload preparations but eagerly invalidates tutor context.
            p1=s.prepare('One.txt');p2=s.prepare('Two.txt');self.assertIsNone(s.tutoring._turn)
            s.admit(p1['id'],'One.txt',['one'],True,True);s.admit(p2['id'],'Two.txt',['two'],True,True)
    def test_prepared_component_callable_is_one_shot_and_cancel_before_run_zero_inference(self):
        with tempfile.TemporaryDirectory() as d:
            b=Broker(d);b.grant('selected','source-fixture');b.register_source('selected:t',b'line\n','v1','selected')
            r=Mock();r.complete.return_value=completion({'answer':'Line explanation','evidence_ids':['u0'],'limit_ids':[]});t=TutorFollowup(b,r)
            op=t.begin('selected:t','Explain');t.cancel()
            with self.assertRaisesRegex(Exception,'canceled'):op()
            r.complete.assert_not_called()
            with self.assertRaisesRegex(Exception,'consumed'):op()
            op=t.begin('selected:t','Explain');op()
            with self.assertRaisesRegex(Exception,'consumed'):op()
            r.complete.assert_called_once()

SCRIPT=_DRIVER.split('(async()=>{')[0]+r'''
(async()=>{
 const sha='a'.repeat(64),row={id:'file',filename:'Synthetic.txt',kind:'text',eligible:true,source_id:'selected:file',sha256:sha};
 const id='00000000-0000-4000-8000-000000000001';
 const base={status:'source-tutor-explanation',profile:'selected-text-tutor-v1',authority:'unverified text-only interpretation',schedule_eligible:false,contact_verified:false,calculation_verified:false,time:null,effects:[],answer:'A bounded explanation',attachment:{...row,status:'attachment-stored'},evidence:[{unit_id:'u0',quote:'Exact source\n',citation:{source_id:row.source_id,sha256:sha,revision:'v1',start:0,end:13,offset_basis:'utf8-bytes',grant_generation:1,store_epoch:'epoch'}}],qualifications:[],previous_turn_used:false,followup:{turn_id:id,source_key:[row.source_id,'v1',sha,1,'epoch'],eligible_seconds:300}};
 async function page(){const p=await boot();p.run('modelState="ready";selectAttachment('+JSON.stringify(row)+')');p.handlers['attachment-tutor']=()=>base;p.get('chat-text').value='Explain step by step';await p.run('sendChat({preventDefault(){}})');return p;}
 async function ask(p,text,value){p.handlers['attachment-tutor-followup']=()=>value;p.handlers['attachment-answer']=()=>({status:'insufficient-evidence'});p.get('chat-text').value=text;await p.run('sendChat({preventDefault(){}})');}
 const p=await page();await ask(p,'Explain again',{...base,previous_turn_used:true,answer:'FOLLOWUP_VISIBLE',followup:{...base.followup,turn_id:'00000000-0000-4000-8000-000000000002'}});
 const good=p.get('chat-transcript').textContent,commands=p.calls.map(c=>c.cmd),bad=[];
 for(const mutate of [v=>v.previous_turn_used=false,v=>v.followup.source_key[1]='wrong',v=>v.followup.source_key[3]=2,v=>v.followup.source_key[4]='wrong',v=>v.followup.eligible_seconds=301,v=>v.followup.turn_id=['bad']]){
  const q=await page(),v=JSON.parse(JSON.stringify(base));v.answer='INVALID_CONTEXT_PROSE';v.previous_turn_used=true;mutate(v);await ask(q,'Explain again',v);bad.push(q.get('chat-transcript').textContent);
 }
 const routes=[];
 for(const text of ['Why is revenue included?','I still need the date','Do not explain again','What is this?']){const q=await page();await ask(q,text,base);routes.push(q.calls.at(-1).cmd);}
 const natural=[];
 for(const question of ["Explain that differently.","Could you explain it differently?","Rephrase that.","I’m still confused."]){
   const q=await page();
   await ask(q,question,{...base,previous_turn_used:true,answer:"NATURAL_FOLLOWUP",
     followup:{...base.followup,turn_id:"00000000-0000-4000-8000-000000000002"}});
   natural.push({command:q.calls.at(-1),visible:q.get("chat-transcript").textContent.includes("NATURAL_FOLLOWUP"),question});
 }
 const changed=await page();
 changed.run('selectAttachment({...activeAttachment,id:"other",source_id:"selected:other",eligible:true})');
 await ask(changed,"Rephrase that.",base);
 const late=[];
 for(const action of ['clearChat()','stopModel()','forgetAttachment(activeAttachment)','selectAttachment({...activeAttachment,id:"other",eligible:true})']){
  const q=await page(),hold=deferred();q.handlers['attachment-tutor-followup']=()=>hold.promise;q.get('chat-text').value='Explain again';const pending=q.run('sendChat({preventDefault(){}})');await flush();await q.run(action);hold.resolve({...base,previous_turn_used:true,answer:'LATE_FOLLOWUP'});await pending;late.push({text:q.get('chat-transcript').textContent,context:q.run('tutorContext')});
 }
 const rejected=await page();await ask(rejected,'Explain again',{status:'rejected',reason:'PRIVATE_UNKNOWN'});await ask(rejected,'Explain again',base);
 process.stdout.write(JSON.stringify({good,commands,bad,routes,natural,changed:changed.calls.at(-1),late,rejected:rejected.get('chat-transcript').textContent,last:rejected.calls.at(-1).cmd}));
})().catch(e=>{process.stderr.write(e.stack);process.exitCode=1;});
'''
class FollowupDOMTests(unittest.TestCase):
    def test_actual_app_context_witness_one_call_and_stale_receipt_races(self):
        p=Path(__file__).resolve().parents[1]/'ui/app.js';r=subprocess.run(['node','-e',SCRIPT,str(p)],capture_output=True,text=True,timeout=15)
        self.assertEqual(r.returncode,0,r.stderr);v=json.loads(r.stdout)
        self.assertIn('FOLLOWUP_VISIBLE',v['good']);self.assertIn('previous UNVERIFIED',v['good']);self.assertEqual(v['commands'],['model-status','attachment-tutor','attachment-tutor-followup'])
        for text in v['bad']:self.assertNotIn('INVALID_CONTEXT_PROSE',text)
        self.assertEqual(v['routes'],['attachment-answer']*4)
        for case in v['natural']:
            self.assertTrue(case['visible'])
            self.assertEqual(case['command'], {'cmd':'attachment-tutor-followup','id':'file',
                'turn_id':'00000000-0000-4000-8000-000000000001','question':case['question']})
        self.assertEqual(v['changed']['cmd'],'attachment-answer')
        self.assertEqual(v['changed']['id'],'other')
        for row in v['late']:self.assertNotIn('LATE_FOLLOWUP',row['text']);self.assertIsNone(row['context'])
        self.assertNotIn('PRIVATE_UNKNOWN',v['rejected']);self.assertEqual(v['last'],'attachment-answer')
