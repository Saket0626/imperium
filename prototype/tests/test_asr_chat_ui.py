"""Execute real chat script with controlled file/HTTP doubles; never send transcript."""
import json
from pathlib import Path
import subprocess
import unittest
from tests.test_chat_start import _DRIVER

SCRIPT=(_DRIVER.split('(async()=>{')[0]
 .replace(' setAttribute(){}',' focus(){} setAttribute(){}')
 .replace('const b=JSON.parse(o.body);',"const b=url==='/api/asr-file'?{cmd:'audio-binary',headers:o.headers,byteLength:o.body.byteLength}:JSON.parse(o.body);")
 .replace('return {json:async()=>result};','return {ok:true,json:async()=>result};'))+r'''
(async()=>{
 const id='00000000-0000-4000-8000-000000000027';
 async function ready(bridge,accounts){
  const p=await boot(bridge,accounts);p.reads=0;
  p.file={name:'synthetic.wav',size:100,arrayBuffer:async()=>{p.reads++;return new Uint8Array(100).buffer;}};
  p.get('asr-file').files=[p.file];
  p.handlers['asr-prepare']=()=>({status:'asr-prepared',id,epoch:7});
  p.handlers['audio-binary']=()=>({status:'asr-transcript',id,epoch:7,text:'Do not send an email.'});
  await p.run('chooseASR()');return p;
 }
 const normal=await ready();const before={reads:normal.reads,commands:normal.calls.map(x=>x.cmd)};
 await normal.run('confirmASR()');const normalText=normal.get('chat-text').value;const normalStatus=normal.get('asr-status').textContent;await normal.run('clearChat()');const clearedInserted=normal.get('chat-text').value;
 const edited=await ready(),eh=deferred();edited.handlers['audio-binary']=()=>eh.promise;
 const ep=edited.run('confirmASR()');await flush();edited.get('chat-text').value='Typed wins';edited.get('chat-text').listeners.input();
 eh.resolve({status:'asr-transcript',id,epoch:7,text:'LATE_SENTINEL'});await ep;
 const cleared=await ready(),ch=deferred();cleared.handlers['audio-binary']=()=>ch.promise;
 const cp=cleared.run('confirmASR()');await flush();await cleared.run('clearChat()');
 ch.resolve({status:'asr-transcript',id,epoch:7,text:'CLEAR_SENTINEL'});await cp;
 const prepared=await ready(),ph=deferred();prepared.handlers['asr-prepare']=()=>ph.promise;
 const pp=prepared.run('confirmASR()');await flush();prepared.run('clearASR(true)');ph.resolve({status:'asr-prepared',id,epoch:7});await pp;
 const wrong=await ready();wrong.handlers['audio-binary']=()=>({status:'asr-transcript',id,epoch:8,text:'WRONG_EPOCH'});await wrong.run('confirmASR()');
 const huge=await ready();huge.file.size=2097153;huge.get('asr-file').files=[huge.file];huge.run('chooseASR()');await huge.run('confirmASR()');
 const existing=await ready();existing.get('chat-text').value='My unsent draft';await existing.run('confirmASR()');
 const native=[], origin="https://school.example.test";
 const professor=await ready({messageHandlers:{canvasAssignment:{postMessage:async request=>{
   native.push(request);
   if(request.course_clue)return {profile:"canvas-discover-courses-v1",origin,
     course_clue:"ACCT",coverage_complete:false,matches:[
       {course_id:"82",code:"ACCT 1",name:"Accounting A"},
       {course_id:"83",code:"ACCT 2",name:"Accounting B"}]};
   return null;
 }}}},"canvas");
 professor.handlers["audio-binary"]=()=>({status:"asr-transcript",id,epoch:7,text:"Email my ACCT professor."});
 await professor.run("confirmASR()");
 const dictated=professor.get("chat-text").value;
 const beforeSend=[...native];
 const chat=professor.get("chat-transcript"), walk=node=>[node,...node.children.flatMap(walk)];
 await professor.run("sendChat({preventDefault(){}})");
 const courseB=walk(chat).find(el=>el.textContent==="ACCT 2 · Accounting B" && el.listeners.click);
 if(!courseB)throw Error("No second course choice: "+chat.textContent+" "+JSON.stringify(native));
 await courseB.listeners.click();
 const professorFlow={dictated,beforeSend,native,transcript:chat.textContent,commands:professor.calls.map(x=>x.cmd)};
 process.stdout.write(JSON.stringify({before,professorFlow,normal:{commands:normal.calls.map(x=>x.cmd),text:normalText,status:normalStatus,clearedInserted,body:normal.calls.find(x=>x.cmd==='audio-binary'),transcript:normal.get('chat-transcript').textContent},edited:{text:edited.get('chat-text').value,status:edited.get('asr-status').textContent},cleared:{text:cleared.get('chat-text').value,transcript:cleared.get('chat-transcript').textContent},prepared:{reads:prepared.reads,commands:prepared.calls.map(x=>x.cmd)},wrong:wrong.get('chat-text').value,huge:{reads:huge.reads,commands:huge.calls.map(x=>x.cmd)},existing:existing.get('chat-text').value}));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
'''

class ASRChatUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path=Path(__file__).resolve().parents[1]/'ui'/'app.js'
        result=subprocess.run(['node','-e',SCRIPT,str(path)],capture_output=True,text=True,timeout=10)
        if result.returncode:raise AssertionError(result.stderr)
        if not result.stdout:raise AssertionError('ASR scenario did not settle')
        cls.report=json.loads(result.stdout)

    def test_explicit_local_use_inserts_editable_text_without_send_or_model(self):
        r=self.report
        self.assertEqual(r['before']['reads'],0)
        self.assertNotIn('audio-binary',r['before']['commands'])
        self.assertEqual(r['normal']['text'],'Do not send an email.')
        self.assertEqual(r['normal']['clearedInserted'],'')
        self.assertIn('Nothing sent',r['normal']['status'])
        self.assertEqual(r['normal']['body']['byteLength'],100)
        self.assertEqual(r['normal']['body']['headers']['Content-Type'],'audio/wav')
        self.assertEqual(r['normal']['body']['headers']['X-Imperium-ASR-Acknowledged'],'local-only')
        self.assertNotIn('agent-chat',r['normal']['commands']);self.assertNotIn('model-start',r['normal']['commands'])
        self.assertNotIn('Do not send an email.',r['normal']['transcript'])

    def test_dictated_professor_request_requires_submit_and_course_choice(self):
        flow = self.report["professorFlow"]
        self.assertEqual(flow["dictated"], "Email my ACCT professor.")
        self.assertEqual(flow["beforeSend"], [])
        self.assertEqual(flow["native"], [{"course_clue": "ACCT"}, {"syllabus_course_id": "83"}])
        self.assertIn("ACCT 1 · Accounting A", flow["transcript"])
        self.assertIn("The syllabus read was unavailable or canceled.", flow["transcript"])
        self.assertNotIn("agent-chat", flow["commands"])
        self.assertNotIn("model-start", flow["commands"])

    def test_edits_clear_cancel_and_response_identity_cannot_publish_stale_text(self):
        r=self.report
        self.assertEqual(r['edited']['text'],'Typed wins');self.assertIn('late transcript was discarded',r['edited']['status'])
        self.assertEqual(r['cleared']['text'],'');self.assertNotIn('CLEAR_SENTINEL',r['cleared']['transcript'])
        self.assertEqual(r['prepared']['reads'],0);self.assertNotIn('audio-binary',r['prepared']['commands'])
        self.assertEqual(r['wrong'],'');self.assertEqual(r['huge']['reads'],0)
        self.assertNotIn('audio-binary',r['huge']['commands'])
        self.assertEqual(r['existing'],'My unsent draft')
