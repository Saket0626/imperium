"""Lifecycle browser doubles: never Chrome, a model or network."""
import json
from pathlib import Path
import subprocess
import unittest
from tests.test_chat_start import _DRIVER

SCRIPT=_DRIVER.split('(async()=>{')[0]+r'''
(async()=>{
 const prepared={status:'prepared',id:'00000000-0000-4000-8000-000000000001',intent:'browser.doordash-home',application:'Google Chrome',url:'https://www.doordash.com/'};
 const normal=await boot();normal.run('modelState="error";updateCompanionControls()');
 normal.handlers['browser-prepare']=()=>prepared;normal.handlers['browser-launch']=()=>({...prepared,status:'launch-requested'});
 normal.get('chat-text').value='Open DoorDash in Chrome';await normal.run('sendChat({preventDefault(){}})');
 const late=await boot(),held=deferred();late.handlers['browser-prepare']=()=>held.promise;
 late.get('chat-text').value='Open DoorDash';const pending=late.run('sendChat({preventDefault(){}})');await flush();
 await late.run('clearChat()');held.resolve(prepared);await pending;
 const wrong=await boot();wrong.handlers['browser-prepare']=()=>({...prepared,url:'https://evil.invalid'});
 wrong.get('chat-text').value='Open DoorDash';await wrong.run('sendChat({preventDefault(){}})');
 const dispatched=await boot(),reply=deferred();dispatched.handlers['browser-prepare']=()=>prepared;
 dispatched.handlers['browser-launch']=()=>reply.promise;dispatched.get('chat-text').value='Open DoorDash';
 const dp=dispatched.run('sendChat({preventDefault(){}})');await flush();await dispatched.run('stopModel()');
 reply.resolve({...prepared,status:'launch-requested'});await dp;
 process.stdout.write(JSON.stringify({normal:{calls:normal.calls,text:normal.get('chat-transcript').textContent,busy:normal.run('chatBusy')},late:late.calls,wrong:wrong.calls,stopped:dispatched.get('chat-transcript').textContent}));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
'''


class BrowserChatTests(unittest.TestCase):
    def test_direct_chat_uses_no_model_and_clear_blocks_late_prepare(self):
        script=Path(__file__).resolve().parents[1]/'ui'/'app.js'
        result=subprocess.run(['node','-e',SCRIPT,str(script)],capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)
        value=json.loads(result.stdout)
        self.assertEqual([v['cmd'] for v in value['normal']['calls']],['model-status','browser-prepare','browser-launch'])
        self.assertIn('not verified the loaded page',value['normal']['text'])
        self.assertFalse(value['normal']['busy'])
        self.assertNotIn('browser-launch',[v['cmd'] for v in value['late']])
        self.assertNotIn('browser-launch',[v['cmd'] for v in value['wrong']])
        self.assertNotIn('requested Google Chrome',value['stopped'])
