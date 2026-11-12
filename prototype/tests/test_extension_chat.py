"""UI lifecycle with fake timers and receipts; no real extension or navigation."""
import json
from pathlib import Path
import subprocess
import unittest
from tests.test_chat_start import _DRIVER


SCRIPT = _DRIVER.split('(async()=>{')[0] + r'''
(async()=>{
 const prepared={status:'prepared',id:'synthetic-operation',intent:'browser.doordash-home',application:'Google Chrome',url:'https://www.doordash.com/'};
 async function start(){
  const h=await boot();h.handlers['browser-prepare']=()=>prepared;
  h.handlers['browser-launch']=()=>({status:'extension-queued'});
  h.get('chat-text').value='Open DoorDash';
  const pending=h.run('sendChat({preventDefault(){}})');await flush();return {h,pending};
 }
 const opened=await start();opened.h.handlers['browser-operation']=()=>({status:'extension-reported-opened',page:'not-observed'});
 opened.h.timers.shift()();await opened.pending;
 const clear=await start();await clear.h.run('clearChat()');clear.h.timers.shift()();await clear.pending;
 const stop=await start();await stop.h.run('stopModel()');stop.h.timers.shift()();await stop.pending;
 const late=await start(),receipt=deferred();late.h.handlers['browser-operation']=()=>receipt.promise;
 late.h.timers.shift()();await flush();await late.h.run('clearChat()');
 receipt.resolve({status:'extension-reported-opened'});await late.pending;
 const queued=await start();queued.h.handlers['browser-cancel']=()=>({status:'extension-unknown'});queued.h.handlers['browser-operation']=()=>({status:'extension-dispatched'});
 for(let i=0;i<20;i++){queued.h.timers.shift()();await flush();}await queued.pending;
 const cap=await boot();cap.handlers['browser-prepare']=()=>({status:'extension-limit'});
 cap.get('chat-text').value='Open DoorDash';await cap.run('sendChat({preventDefault(){}})');
 function snapshot(x){return {calls:x.h.calls,text:x.h.get('chat-transcript').textContent,busy:x.h.run('chatBusy'),timers:x.h.timers.length};}
 process.stdout.write(JSON.stringify({opened:snapshot(opened),clear:snapshot(clear),stop:snapshot(stop),late:snapshot(late),queued:snapshot(queued),cap:snapshot({h:cap})}));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
'''


class ExtensionChatTests(unittest.TestCase):
    def test_receipt_polling_is_bounded_and_clear_stop_discard_late_results(self):
        script = Path(__file__).resolve().parents[1] / 'ui' / 'app.js'
        result = subprocess.run(['node', '-e', SCRIPT, str(script)], capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout, 'UI promise did not settle')
        values = json.loads(result.stdout)
        opened = values['opened']
        self.assertIn('extension reports', opened['text'])
        self.assertIn('not been independently verified', opened['text'])
        for name in ('clear', 'stop'):
            self.assertNotIn('browser-operation', [c['cmd'] for c in values[name]['calls']])
        for name in ('clear', 'stop', 'late'):
            self.assertNotIn('extension reports', values[name]['text'])
        queued = values['queued']
        self.assertEqual(sum(c['cmd'] == 'browser-operation' for c in queued['calls']), 20)
        self.assertEqual(sum(c['cmd'] == 'browser-launch' for c in queued['calls']), 1)
        self.assertIn('outcome is unknown', queued['text'])
        self.assertEqual(sum(c['cmd'] == 'browser-cancel' for c in queued['calls']), 1)
        self.assertIn('Restart Imperium', values['cap']['text'])
        self.assertNotIn('browser-launch', [c['cmd'] for c in values['cap']['calls']])
        for value in values.values():
            self.assertFalse(value['busy'])
            self.assertEqual(value['timers'], 0)
            self.assertNotIn('model-start', [c['cmd'] for c in value['calls']])
