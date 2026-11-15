"""Real HTTP/session and actual app.js with synthetic injected completion only."""
import json
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import Mock
from imperium.broker import Broker
from imperium.local_model import FixtureCompletion
from imperium.selected_uploads import UploadSession
from tests.test_chat_start import _DRIVER
from tests import test_web_chat as helpers

GOOD={'answer':'Model reasoning:290 -184 =106 dollars, for two days only.', 'evidence_ids':['u0'], 'limit_ids':['u1']}
SOURCE=['Revenue290; expenses184.\n','Two days only; fictional exercise.\n']

def completion(value=GOOD): return FixtureCompletion(json.dumps(value), .1)

class TutorHTTPTests(unittest.TestCase):
    setUp=helpers.ChatHTTPTests.setUp
    tearDown=helpers.ChatHTTPTests.tearDown
    post=helpers.ChatHTTPTests.post
    def admit(self):
        return self.server.uploads.store.admit('00000000-0000-4000-8000-000000000001','Synthetic.txt',SOURCE,True,True)
    def test_closed_protected_command_and_single_tutor_call(self):
        r=self.admit(); self.predictor.complete=Mock(return_value=completion())
        body={'cmd':'attachment-tutor','id':r['id'],'question':'Explain step by step'}
        self.assertEqual(self.post(dict(body,model='cloud'))[0],400)
        self.assertEqual(self.post(dict(body,question=True))[0],400)
        self.assertEqual(self.post(body,token='wrong')[0],403)
        self.predictor.complete.assert_not_called()
        status,out=self.post(body);self.assertEqual(status,200)
        self.assertEqual(out['profile'],'selected-text-tutor-v1');self.assertEqual(out['attachment'],r)
        self.assertEqual(out['evidence'][0]['quote'],SOURCE[0]);self.assertEqual(out['qualifications'][0]['quote'],SOURCE[1])
        self.predictor.complete.assert_called_once();self.assertEqual(self.predictor.complete.call_args.kwargs,{'max_tokens':512})
        self.assertEqual(self.server.broker.effects(),[]);self.assertEqual(self.server.companion._history,[])
        self.assertFalse(out['contact_verified']);self.assertFalse(out['calculation_verified']);self.assertIsNone(out['time'])
    def test_null_and_forgotten_source_do_not_guess_or_call_again(self):
        r=self.admit();self.predictor.complete=Mock(return_value=completion({'answer':None,'evidence_ids':[],'limit_ids':[]}))
        body={'cmd':'attachment-tutor','id':r['id'],'question':'What is missing?'}
        out=self.post(body)[1];self.assertEqual(out['status'],'insufficient-evidence');self.assertIsNone(out['answer'])
        self.post({'cmd':'attachment-forget','id':r['id']});out=self.post(body)[1]
        self.assertNotEqual(out.get('status'),'source-tutor-explanation');self.assertEqual(self.predictor.complete.call_count,1)
    def test_clear_stop_forget_discard_held_http_tutor_completion(self):
        for command in ['chat-clear','model-stop','attachment-forget']:
            with self.subTest(command=command):
                r=self.admit();started=threading.Event();release=threading.Event();results=[]
                def held(*a,**k):
                    started.set()
                    if not release.wait(5): raise RuntimeError('release timeout')
                    return completion()
                self.predictor.complete=held
                def ask():results.append(self.post({'cmd':'attachment-tutor','id':r['id'],'question':'Walk me through this'}))
                t=threading.Thread(target=ask);t.start()
                try:
                    self.assertTrue(started.wait(3));self.post({'cmd':command,**({'id':r['id']} if command=='attachment-forget' else {})})
                finally:release.set();t.join(4)
                self.assertFalse(t.is_alive());self.assertEqual(len(results),1)
                self.assertNotEqual(results[0][1].get('status'),'source-tutor-explanation');self.assertEqual(self.server.broker.effects(),[])
    def test_plain_question_remains_brief_and_does_not_run_tutor(self):
        r=self.admit();self.predictor.complete=Mock(return_value=FixtureCompletion('{"answer":"Two days","quote":"Two days only"}',.1))
        out=self.post({'cmd':'attachment-answer','id':r['id'],'question':'Which period?'})[1]
        self.assertEqual(out['profile'],'selected-text-answer-v2');self.predictor.complete.assert_called_once()
        self.assertEqual(self.predictor.complete.call_args.kwargs,{})

class TutorSessionTests(unittest.TestCase):
    def test_brief_and_tutor_turns_cancel_each_other_without_history(self):
        with tempfile.TemporaryDirectory() as d:
            b=Broker(d);started=threading.Event();release=threading.Event();calls=[]
            class R:
                def complete(self,prompt,**kw):
                    calls.append(kw)
                    if len(calls)==1:started.set();release.wait(5)
                    return completion() if kw else FixtureCompletion('{"answer":"Two days","quote":"Two days only"}',.1)
            s=UploadSession(b,R());r=s.store.admit('00000000-0000-4000-8000-000000000001','Synthetic.txt',SOURCE,True,True);out=[]
            def first():
                try:out.append(s.tutor(r['id'],'Explain'))
                except Exception as e:out.append(str(e))
            t=threading.Thread(target=first);t.start()
            try:self.assertTrue(started.wait(3));self.assertEqual(s.answer(r['id'],'Which period?')['profile'],'selected-text-answer-v2')
            finally:release.set();t.join(4)
            self.assertFalse(t.is_alive());self.assertIn('canceled',out[0]);self.assertEqual(calls,[{'max_tokens':512},{}]);self.assertEqual(b.effects(),[])

SCRIPT=_DRIVER.split('(async()=>{')[0]+r'''
(async()=>{
 const sha='a'.repeat(64), row={id:'selection',filename:'Synthetic.txt',kind:'text',eligible:true,source_id:'selected:selection',sha256:sha};
 const cite=(id,text,start)=>({unit_id:id,quote:text,citation:{source_id:row.source_id,sha256:sha,revision:'selected-text-v1',start,end:start+new TextEncoder().encode(text).length,offset_basis:'utf8-bytes',grant_generation:1,store_epoch:'epoch'}});
 const base={status:'source-tutor-explanation',profile:'selected-text-tutor-v1',authority:'unverified text-only interpretation',schedule_eligible:false,contact_verified:false,calculation_verified:false,time:null,effects:[],answer:'290 minus184 equals106 for two days only.',attachment:{...row,status:'attachment-stored'},evidence:[cite('u0','Revenue290; expenses184.\n',0)],qualifications:[cite('u1','Two days only; fictional.\n',25)]};
 async function page(){const p=await boot();p.run('modelState="ready";selectAttachment('+JSON.stringify(row)+')');return p;}
 async function send(p,value,text='Explain step by step'){p.handlers['attachment-tutor']=()=>value;p.get('chat-text').value=text;await p.run('sendChat({preventDefault(){}})');return p.get('chat-transcript').textContent;}
 const p=await page(),good=await send(p,base),bad=[];
 for(const alter of [v=>v.qualifications[0].citation.store_epoch='wrong',v=>v.qualifications[0].citation.grant_generation=2,v=>v.evidence[0].citation.sha256='b'.repeat(64),v=>v.qualifications[0].unit_id='u0',v=>v.evidence[0].unit_id=['u0'],v=>v.qualifications[0].citation.start=1,v=>v.contact_verified=true,v=>v.calculation_verified=true,v=>v.time='Friday',v=>v.answer='x\u0085'.repeat(151),v=>v.effects=['send']]){
  const v=JSON.parse(JSON.stringify(base));v.answer='PRIVATE_UNUSABLE_TUTOR';alter(v);const q=await page();bad.push(await send(q,v));
 }
 const none=await page(),nullText=await send(none,{...base,status:'insufficient-evidence',answer:null,evidence:[],qualifications:[]});
 const literal=await page(),literalText=await send(literal,{...base,answer:'<img src=x onerror=send()> is model text.'});
 const late=[];
 for(const action of ['clearChat()','stopModel()','forgetAttachment(activeAttachment)','selectAttachment({...activeAttachment,id:"other",eligible:true})']){
  const q=await page(),hold=deferred();q.handlers['attachment-tutor']=()=>hold.promise;q.get('chat-text').value='Walk me through this';const pending=q.run('sendChat({preventDefault(){}})');await flush();await q.run(action);hold.resolve({...base,answer:'STALE_TUTOR'});await pending;late.push(q.get('chat-transcript').textContent);
 }
 const brief=await page();brief.handlers['attachment-answer']=()=>({status:'insufficient-evidence'});brief.get('chat-text').value='What is this?';await brief.run('sendChat({preventDefault(){}})');
 process.stdout.write(JSON.stringify({good,bad,nullText,literalText,late,commands:p.calls.map(c=>c.cmd),brief:brief.calls.map(c=>c.cmd)}));
})().catch(e=>{process.stderr.write(e.stack);process.exitCode=1;});
'''

class TutorDOMTests(unittest.TestCase):
    def test_actual_app_tutor_routing_all_or_nothing_receipts_and_races(self):
        p=Path(__file__).resolve().parents[1]/'ui/app.js'
        r=subprocess.run(['node','-e',SCRIPT,str(p)],capture_output=True,text=True,timeout=15)
        self.assertEqual(r.returncode,0,r.stderr);self.assertTrue(r.stdout)
        v=json.loads(r.stdout);self.assertIn('equals106',v['good']);self.assertIn('Two days only',v['good']);self.assertIn('UNVERIFIED',v['good'])
        self.assertLess(v['good'].index('Two days only; fictional.'),v['good'].index('290 minus184 equals106'))
        self.assertIn('Nothing scheduled or sent',v['good']);self.assertEqual(v['commands'],['model-status','attachment-tutor'])
        self.assertEqual(v['brief'],['model-status','attachment-answer'])
        for text in v['bad']:self.assertNotIn('PRIVATE_UNUSABLE_TUTOR',text);self.assertIn('No explanation was displayed',text)
        self.assertIn('does not prove',v['nullText']);self.assertIn('<img src=x onerror=send()>',v['literalText'])
        for text in v['late']:self.assertNotIn('STALE_TUTOR',text)
