"""UI lifecycle with fake timers and receipts; no real extension or navigation."""
import json
from pathlib import Path
import subprocess
import unittest
from tests.test_chat_start import _DRIVER


SCRIPT = _DRIVER.split('(async()=>{')[0] + r'''
(async()=>{
 const prepared={status:'prepared',id:'00000000-0000-4000-8000-000000000001',intent:'browser.doordash-home',application:'Google Chrome',url:'https://www.doordash.com/'};
 async function start(){
  const h=await boot();h.handlers['browser-prepare']=()=>prepared;
  h.handlers['browser-launch']=()=>({...prepared,status:'extension-queued'});
  h.get('chat-text').value='Open DoorDash';
  const pending=h.run('sendChat({preventDefault(){}})');await flush();return {h,pending};
 }
 const opened=await start();opened.h.handlers['browser-operation']=()=>({...prepared,status:'extension-reported-opened',page:'not-observed'});
 opened.h.timers.shift()();await opened.pending;
 const clear=await start();await clear.h.run('clearChat()');clear.h.timers.shift()();await clear.pending;
 const stop=await start();await stop.h.run('stopModel()');stop.h.timers.shift()();await stop.pending;
 const late=await start(),receipt=deferred();late.h.handlers['browser-operation']=()=>receipt.promise;
 late.h.timers.shift()();await flush();await late.h.run('clearChat()');
 receipt.resolve({...prepared,status:'extension-reported-opened'});await late.pending;
 const queued=await start();queued.h.handlers['browser-cancel']=()=>({...prepared,status:'extension-unknown'});queued.h.handlers['browser-operation']=()=>({...prepared,status:'extension-dispatched'});
 for(let i=0;i<20;i++){queued.h.timers.shift()();await flush();}await queued.pending;
 const unavailable=await boot();
 unavailable.handlers['browser-prepare']=()=>{throw Error('Synthetic prepare error');};
 unavailable.get('chat-text').value='Open DoorDash';await unavailable.run('sendChat({preventDefault(){}})');
 const uncertain=await boot();
 uncertain.handlers['browser-prepare']=()=>prepared;
 uncertain.handlers['browser-launch']=()=>{throw Error('Synthetic launch error');};
 uncertain.get('chat-text').value='Open DoorDash';await uncertain.run('sendChat({preventDefault(){}})');
 const missing=await start();
 missing.h.handlers['browser-operation']=()=>null;
 missing.h.timers.shift()();await missing.pending;
 const unknown=await start();
 unknown.h.handlers['browser-operation']=()=>({...prepared,status:'toString'});
 unknown.h.timers.shift()();await unknown.pending;
 const foreign=await start();
 foreign.h.handlers['browser-operation']=()=>({...prepared,id:'foreign',status:'extension-reported-opened'});
 foreign.h.timers.shift()();await foreign.pending;
 const cap=await boot();cap.handlers['browser-prepare']=()=>({status:'extension-limit'});
 cap.get('chat-text').value='Open DoorDash';await cap.run('sendChat({preventDefault(){}})');
 function snapshot(x){return {calls:x.h.calls,text:x.h.get('chat-transcript').textContent,busy:x.h.run('chatBusy'),timers:x.h.timers.length};}
 process.stdout.write(JSON.stringify({opened:snapshot(opened),clear:snapshot(clear),stop:snapshot(stop),late:snapshot(late),queued:snapshot(queued),cap:snapshot({h:cap}),unavailable:snapshot({h:unavailable}),uncertain:snapshot({h:uncertain}),missing:snapshot(missing),unknown:snapshot(unknown),foreign:snapshot(foreign)}));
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
        self.assertIn('Restart VANCE', values['cap']['text'])
        self.assertNotIn('browser-launch', [c['cmd'] for c in values['cap']['calls']])
        self.assertIn('No Chrome launch was requested', values['unavailable']['text'])
        self.assertNotIn('browser-launch', [c['cmd'] for c in values['unavailable']['calls']])
        for name in ('uncertain', 'missing', 'unknown', 'foreign'):
            self.assertIn('Check Chrome before trying again', values[name]['text'])
            self.assertEqual(sum(c['cmd'] == 'browser-launch' for c in values[name]['calls']), 1)
        for value in values.values():
            self.assertFalse(value['busy'])
            self.assertEqual(value['timers'], 0)
            self.assertNotIn('model-start', [c['cmd'] for c in value['calls']])
