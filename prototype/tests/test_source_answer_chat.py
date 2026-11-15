"""Source-bound interpretation in the actual one-chat script; synthetic only."""
import json
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
from imperium.broker import Broker
from imperium.local_model import FixtureCompletion
from imperium.selected_uploads import UploadSession
from tests.test_chat_start import _DRIVER

SCRIPT=_DRIVER.split('(async()=>{')[0]+r'''
(async()=>{
 const sha='a'.repeat(64),row={id:'selection',filename:'Synthetic.txt',kind:'text',eligible:true,source_id:'selected:selection',sha256:sha};
 const base={status:'answered-from-source',profile:'selected-text-answer-v2',authority:'text-only',schedule_eligible:false,effects:[],answer:'The café closes Friday; this may need confirmation.',quote:'café Friday',attachment:{...row,status:'attachment-stored'},citation:{source_id:row.source_id,sha256:sha,revision:'selected-text-v1',start:3,end:15,offset_basis:'utf8-bytes',grant_generation:1,store_epoch:'epoch'}};
 // UTF8 quote length is 12, including the accented character.
 async function page(){const p=await boot();p.run('modelState="ready";selectAttachment('+JSON.stringify(row)+')');return p;}
 async function send(p,result){p.handlers['attachment-answer']=()=>result;p.get('chat-text').value='Explain the source';await p.run('sendChat({preventDefault(){}})');return p.get('chat-transcript').textContent;}
 const normal=await page(),good=await send(normal,base);
 const bad=[];
 for(const alter of [p=>p.citation.sha256='b'.repeat(64),p=>p.attachment.id='other',p=>p.effects=['send'],p=>p.citation.end++,p=>p.answer='x'.repeat(1025),p=>p.schedule_eligible=true]){
  const value=JSON.parse(JSON.stringify(base));value.answer='PRIVATE_WRONG_ANSWER';alter(value);const p=await page();bad.push(await send(p,value));
 }
 const nullPage=await page(),none=await send(nullPage,{...base,status:'insufficient-evidence',citation:null,answer:'DO_NOT_SHOW_NULL_PROSE'});
 const literal=await page(),literalText=await send(literal,{...base,answer:'<img src=x onerror=send()> is model text.'});
 const late=[];
 for(const action of ['clearChat()','stopModel()']){
  const p=await page(),held=deferred();p.handlers['attachment-answer']=()=>held.promise;p.get('chat-text').value='Explain the source';const pending=p.run('sendChat({preventDefault(){}})');await flush();await p.run(action);held.resolve({...base,answer:'STALE_INTERPRETATION'});await pending;late.push(p.get('chat-transcript').textContent);
 }
 process.stdout.write(JSON.stringify({good,bad,none,literalText,late,commands:normal.calls.map(c=>c.cmd)}));
})().catch(e=>{process.stderr.write(e.stack);process.exitCode=1;});
'''

class SourceAnswerChatTests(unittest.TestCase):
    def test_actual_chat_discloses_interpretation_binds_receipt_and_discards_stale(self):
        app=Path(__file__).resolve().parents[1]/'ui/app.js'
        r=subprocess.run(['node','-e',SCRIPT,str(app)],capture_output=True,text=True,timeout=15)
        self.assertEqual(r.returncode,0,r.stderr);self.assertTrue(r.stdout)
        v=json.loads(r.stdout)
        self.assertIn('The café closes Friday',v['good']);self.assertIn('Not independently verified',v['good'])
        self.assertLess(v['good'].index('café Friday'),v['good'].index('The café closes Friday'))
        self.assertIn('Model interpretation:',v['good'])
        self.assertIn('café Friday',v['good']);self.assertIn('Nothing scheduled or sent',v['good'])
        self.assertEqual(v['commands'],['model-status','attachment-answer'])
        for text in v['bad']:
            self.assertNotIn('PRIVATE_WRONG_ANSWER',text);self.assertIn('No interpretation was displayed',text)
        self.assertNotIn('DO_NOT_SHOW_NULL_PROSE',v['none']);self.assertIn('does not prove',v['none'])
        self.assertIn('<img src=x onerror=send()>',v['literalText'])
        for text in v['late']:self.assertNotIn('STALE_INTERPRETATION',text)

    def test_overlapping_text_turn_cancels_earlier_completion_without_history_or_effect(self):
        with tempfile.TemporaryDirectory() as d:
            broker=Broker(d);started=threading.Event();release=threading.Event();counter=[0]
            class Runtime:
                def complete(self,prompt):
                    counter[0]+=1
                    if counter[0]==1:
                        started.set()
                        if not release.wait(5):raise RuntimeError('test release timeout')
                    return FixtureCompletion('{"answer":"Friday","quote":"Friday"}',0.1)
            session=UploadSession(broker,Runtime());receipt=session.store.admit('00000000-0000-4000-8000-000000000001','Synthetic.txt',['Friday'],True,True)
            outcomes=[]
            def first():
                try:outcomes.append(session.answer(receipt['id'],'When?'))
                except Exception as e:outcomes.append(str(e))
            thread=threading.Thread(target=first);thread.start()
            try:
                self.assertTrue(started.wait(5));second=session.answer(receipt['id'],'Explain?')
                self.assertEqual(second['status'],'answered-from-source')
            finally:release.set();thread.join(5)
            self.assertFalse(thread.is_alive());self.assertEqual(len(outcomes),1)
            self.assertIsInstance(outcomes[0],str);self.assertIn('canceled',outcomes[0]);self.assertEqual(broker.effects(),[])
