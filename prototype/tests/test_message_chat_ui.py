"""Actual chat script: supplied Message preview stays out of model/actions."""
import json
from pathlib import Path
import subprocess
import unittest
from tests.test_chat_start import _DRIVER

SCRIPT=_DRIVER.split('(async()=>{')[0]+r'''
(async()=>{
 const p=await boot();p.run('modelState="failed";activeAttachment={id:"message-id",filename:"Synthetic.json",kind:"message"}');
 const response={status:'gmail-message',authority:'supplied-message-claims-only',schedule_eligible:false,coverage:'partial',headers:[{name:'Subject',value:'Synthetic signup'}],texts:[{path:'payload/0',text:'<script>not executed</script>\nRegistration closes Friday; signup unconfirmed.'}],unparsed:[{path:'payload/1',reason:'html'}]};
 p.handlers['message-preview']=()=>response;
 p.get('chat-text').value='show this message';await p.run('sendChat({preventDefault(){}})');
 const text=p.get('chat-transcript').textContent;
 p.handlers['message-list']=()=>({status:'attachments',items:[]});p.get('chat-text').value='show saved messages';await p.run('sendChat({preventDefault(){}})');
 const late=await boot(),held=deferred();late.run('modelState="failed";activeAttachment={id:"message-id",filename:"Synthetic.json",kind:"message"}');late.handlers['message-preview']=()=>held.promise;
 late.get('chat-text').value='read this message';const waiting=late.run('sendChat({preventDefault(){}})');await flush();await late.run('clearChat()');held.resolve(response);await waiting;
 process.stdout.write(JSON.stringify({calls:p.calls,text,late:late.get('chat-transcript').textContent}));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
'''

class MessageChatUITests(unittest.TestCase):
 def test_read_only_message_branch_and_clear(self):
    result=subprocess.run(['node','-e',SCRIPT,str(Path(__file__).resolve().parents[1]/'ui'/'app.js')],capture_output=True,text=True,timeout=10)
    self.assertEqual(result.returncode,0,result.stderr)
    report=json.loads(result.stdout)
    self.assertEqual([c['cmd'] for c in report['calls']],['model-status','message-preview','message-list'])
    self.assertIn('signup unconfirmed',report['text']);self.assertIn('Coverage: partial',report['text'])
    self.assertIn('not your recent inbox',report['text']);self.assertIn('payload/1 (html)',report['text'])
    self.assertIn('<script>not executed</script>',report['text'])
    self.assertNotIn('signup unconfirmed',report['late'])
