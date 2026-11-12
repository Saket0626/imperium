"""Real chat script dispatch and late-result discard, synthetic responses only."""
import json
from pathlib import Path
import subprocess
import unittest
from tests.test_chat_start import _DRIVER

SCRIPT=_DRIVER.split('(async()=>{')[0]+r'''
(async()=>{
 const p=await boot();p.run('modelState="failed";activeAttachment={id:"calendar-id",filename:"Synthetic.ics",kind:"calendar"}');
 const response={status:'projection-preview',authority:'read-only-derived-calendar',schedule_eligible:false,window_start:'2026-10-25T00:00:00Z',window_end:'2026-11-20T00:00:00Z',occurrences:[{summary:'Synthetic moved class',start:'2026-11-09T16:00:00Z',end:'2026-11-09T17:00:00Z',temporal_review:true,elapsed_seconds:7200}],omitted:[{original_start:'2026-11-16T15:00:00Z',reason:'cancelled'}]};
 p.handlers['calendar-project']=()=>response;
 p.get('chat-text').value='project calendar from 2026-10-25T00:00:00Z to 2026-11-20T00:00:00Z';await p.run('sendChat({preventDefault(){}})');
 const text=p.get('chat-transcript').textContent;
 p.get('chat-text').value='show my calendar for the next week';await p.run('sendChat({preventDefault(){}})');
 const late=await boot(),held=deferred();late.run('modelState="failed";activeAttachment={id:"calendar-id",filename:"Synthetic.ics",kind:"calendar"}');late.handlers['calendar-project']=()=>held.promise;
 late.get('chat-text').value='expand this calendar';const waiting=late.run('sendChat({preventDefault(){}})');await flush();await late.run('clearChat()');held.resolve(response);await waiting;
 const empty=await boot();empty.get('chat-text').value='expand this calendar';await empty.run('sendChat({preventDefault(){}})');
 process.stdout.write(JSON.stringify({calls:p.calls,text,lateText:late.get('chat-transcript').textContent,empty:empty.calls}));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
'''


class ProjectionChatUITests(unittest.TestCase):
    def test_explicit_and_default_window_do_not_start_model_or_admit_and_clear_discards(self):
        result=subprocess.run(['node','-e',SCRIPT,str(Path(__file__).resolve().parents[1]/'ui'/'app.js')],capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)
        report=json.loads(result.stdout)
        self.assertEqual([c['cmd'] for c in report['calls']],['model-status','calendar-project','calendar-project'])
        self.assertEqual(report['calls'][1]['start'],'2026-10-25T00:00:00Z')
        from datetime import datetime
        window=report['calls'][2]
        self.assertEqual((datetime.fromisoformat(window['end'].replace('Z','+00:00'))-datetime.fromisoformat(window['start'].replace('Z','+00:00'))).total_seconds(),604800)
        self.assertIn('Synthetic moved class',report['text']);self.assertIn('cancelled in the source',report['text'])
        self.assertIn('Clock change',report['text']);self.assertIn('Nothing has been added',report['text'])
        self.assertNotIn('Synthetic moved class',report['lateText'])
        self.assertEqual([c['cmd'] for c in report['empty']],['model-status'])
