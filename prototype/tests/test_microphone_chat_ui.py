"""Real chat script with a fake capture device: no microphone or browser grant."""
import json
from pathlib import Path
import subprocess
import unittest
from tests.test_asr_chat_ui import SCRIPT as ASR_SCRIPT

PREFIX=ASR_SCRIPT.split('(async()=>{')[0].replace(' focus(){}', ' pause(){} load(){} focus(){}')
PREFIX=PREFIX.replace('window:{addEventListener(){},dispatchEvent(){}},','window:{events:{},addEventListener(name,fn){this.events[name]=fn;},dispatchEvent(){}},')
PREFIX=PREFIX.replace('vm.createContext(context);vm.runInContext(code,context);', r'''vm.createContext(context);
 vm.runInContext(`window.ImperiumMicrophone={Controller:class {
  constructor(o){this.options=o;this.active=false;this.starts=0;this.cancels=0;}
  async start(){this.starts++;this.active=true;this.options.onState('recording');}
  cancel(){if(this.active){this.cancels++;this.active=false;this.options.onState('discarded');}}
  stop(){if(!this.active)return;this.active=false;this.options.onState('ready');this.options.onReady(new Uint8Array(100).buffer);}
 }}`,context);
 vm.runInContext(code,context);''')
SCRIPT=PREFIX+r'''
(async()=>{
 const id='00000000-0000-4000-8000-000000000030';
 const p=await boot(),initial=p.run('microphone.starts');
 p.handlers['asr-prepare']=()=>({status:'asr-prepared',id,epoch:1});
 p.handlers['audio-binary']=()=>({status:'asr-transcript',id,epoch:1,text:'Synthetic captured draft.'});
 p.get('chat-text').value='Unsent typed draft';await p.run('recordMicrophone()');const blocked=p.run('microphone.starts');
 p.get('chat-text').value='';await p.run('recordMicrophone()');const whileRecording=p.calls.map(x=>x.cmd);p.run('microphone.stop()');
 const beforeConfirm={calls:p.calls.map(x=>x.cmd),pending:p.run('pendingASR.size'),text:p.get('chat-text').value,disclosure:p.get('asr-disclosure').textContent};
 await p.run('confirmASR()');
 const typed=await boot();await typed.run('recordMicrophone()');typed.get('chat-text').value='Typing cancels capture';typed.get('chat-text').listeners.input();
 const hidden=await boot();await hidden.run('recordMicrophone()');hidden.run('window.events.pagehide()');
 const cleared=await boot();await cleared.run('recordMicrophone()');await cleared.run('clearChat()');
 process.stdout.write(JSON.stringify({initial,blocked,whileRecording,beforeConfirm,normal:{calls:p.calls.map(x=>x.cmd),text:p.get('chat-text').value,active:p.run('microphone.active')},typed:{active:typed.run('microphone.active'),text:typed.get('chat-text').value,pending:typed.run('pendingASR')},hidden:{active:hidden.run('microphone.active'),pending:hidden.run('pendingASR')},cleared:{active:cleared.run('microphone.active'),pending:cleared.run('pendingASR')}}));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
'''

class MicrophoneChatUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        result=subprocess.run(['node','-e',SCRIPT,str(Path(__file__).resolve().parents[1]/'ui'/'app.js')],capture_output=True,text=True,timeout=10)
        if result.returncode:raise AssertionError(result.stderr)
        cls.report=json.loads(result.stdout)

    def test_capture_is_explicit_and_transcription_then_send_are_separate(self):
        r=self.report
        self.assertEqual(r['initial'],0);self.assertEqual(r['blocked'],0)
        self.assertNotIn('audio-binary',r['whileRecording'])
        self.assertEqual(r['beforeConfirm']['pending'],100)
        self.assertEqual(r['beforeConfirm']['text'],'')
        self.assertNotIn('audio-binary',r['beforeConfirm']['calls'])
        self.assertIn('Capture has stopped',r['beforeConfirm']['disclosure'])
        self.assertEqual(r['normal']['text'],'Synthetic captured draft.')
        self.assertNotIn('model-start',r['normal']['calls']);self.assertNotIn('agent-chat',r['normal']['calls'])
        self.assertFalse(r['normal']['active'])

    def test_typing_clear_and_pagehide_drop_recording(self):
        for key in ['typed','hidden','cleared']:
            self.assertFalse(self.report[key]['active']);self.assertIsNone(self.report[key]['pending'])
        self.assertEqual(self.report['typed']['text'],'Typing cancels capture')
