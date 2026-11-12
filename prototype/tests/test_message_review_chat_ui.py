"""Selected-email extraction uses its route and human role stays unset."""
import json
import subprocess
import unittest
from pathlib import Path
from tests.test_chat_start import _DRIVER
SCRIPT=_DRIVER.split('(async()=>{')[0]+r'''
(async()=>{
 const p=await boot();p.run('modelState="ready";activeAttachment={id:"message-id",filename:"Synthetic.json",kind:"message"}');
 const response={status:'candidates-only',selection_profile:'gmail-whole-plain-part-selection-v2',authority:'supplied-message-claims-only',attachment:{id:'message-id'},batch_id:'message-batch',candidates:[{title:'Synthetic reply',role:null,suggested_role:'reply-needed',time_text:null,quote:'If enrolled, reply Friday.',citation:{basis:'gmail-decoded-part-v1'}}]};
 p.handlers['message-candidates']=()=>response;p.get('chat-text').value='find obligations in this email';await p.run('sendChat({preventDefault(){}})');
 const text=p.get('chat-transcript').textContent;
 p.handlers['plan-review-open']=()=>({status:'review-drafting',draft_id:'draft',version:0,question:'What title?',quote:response.candidates[0].quote,citation:response.candidates[0].citation,suggested_labels:{title:'Synthetic reply',role:null},human:{start:null,end:null},next_field:'title'});
 p.get('chat-text').value='review 1';await p.run('sendChat({preventDefault(){}})');
 const late=await boot(),held=deferred();late.run('modelState="ready";activeAttachment={id:"message-id",filename:"Synthetic.json",kind:"message"}');late.handlers['message-candidates']=()=>held.promise;
 late.get('chat-text').value='find obligations in this message';const waiting=late.run('sendChat({preventDefault(){}})');await flush();await late.run('clearChat()');held.resolve(response);await waiting;
 process.stdout.write(JSON.stringify({calls:p.calls,text,late:late.get('chat-transcript').textContent}));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
'''
class MessageReviewChatUITests(unittest.TestCase):
 def test_message_extraction_role_review_and_late_clear(self):
    r=subprocess.run(['node','-e',SCRIPT,str(Path(__file__).resolve().parents[1]/'ui/app.js')],capture_output=True,text=True,timeout=10)
    self.assertEqual(r.returncode,0,r.stderr);v=json.loads(r.stdout)
    self.assertEqual([x['cmd'] for x in v['calls']],['model-status','message-candidates','plan-review-open'])
    self.assertEqual(v['calls'][-1],dict(cmd='plan-review-open',attachment_id='message-id',batch='message-batch',index=0))
    self.assertIn('role awaiting review',v['text']);self.assertIn('If enrolled, reply Friday.',v['text'])
    self.assertNotIn('No explicit time extracted.',v['text'])
    self.assertIn('Timing remains in the quoted source',v['text'])
    self.assertNotIn('Synthetic reply',v['late'])
