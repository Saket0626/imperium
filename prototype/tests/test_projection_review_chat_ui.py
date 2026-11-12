"""Real chat script dispatches instance ids and leaves human timing unset."""
import json
import subprocess
import unittest
from pathlib import Path
from tests.test_chat_start import _DRIVER
SCRIPT=_DRIVER.split('(async()=>{')[0]+r'''
(async()=>{
 const p=await boot();p.run('modelState="failed";activeAttachment={id:"calendar",filename:"Synthetic.ics",kind:"calendar"}');
 const derived={start:'2026-11-09T16:00:00Z',end:'2026-11-09T17:00:00Z'};
 p.handlers['calendar-project']=()=>({status:'projection-preview',authority:'read-only-derived-calendar',schedule_eligible:false,window_start:'2026-11-01T00:00:00Z',window_end:'2026-11-20T00:00:00Z',occurrences:[],omitted:[],attachment:{id:'calendar'},projection_batch_id:'separate-batch',review_candidates:[{instance_id:'uid\n2026-10-26T14:00:00Z',title:null,derived}]});
 p.get('chat-text').value='show calendar occurrences from 2026-11-01T00:00:00Z to 2026-11-20T00:00:00Z';await p.run('sendChat({preventDefault(){}})');
 p.handlers['projection-review-open']=()=>({status:'review-drafting',draft_id:'draft',version:0,question:'What title?',quote:'RAW COMPONENT',suggested_labels:{title:null,role:null},projection:{instance_id:'uid\n2026-10-26T14:00:00Z',derived,evidence:[]},human:{start:null,end:null},next_field:'title'});
 p.get('chat-text').value='review 1';await p.run('sendChat({preventDefault(){}})');
 const text=p.get('chat-transcript').textContent;
 process.stdout.write(JSON.stringify({calls:p.calls,text}));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
'''
class ProjectionReviewUITests(unittest.TestCase):
 def test_typed_selection_uses_original_identity_without_model_or_autofilled_time(self):
    r=subprocess.run(['node','-e',SCRIPT,str(Path(__file__).resolve().parents[1]/'ui/app.js')],capture_output=True,text=True,timeout=10)
    self.assertEqual(r.returncode,0,r.stderr);v=json.loads(r.stdout)
    self.assertEqual([x['cmd'] for x in v['calls']],['model-status','calendar-project','projection-review-open'])
    self.assertEqual(v['calls'][1],dict(cmd='calendar-project',id='calendar',start='2026-11-01T00:00:00Z',end='2026-11-20T00:00:00Z'))
    self.assertEqual(v['calls'][-1],dict(cmd='projection-review-open',attachment_id='calendar',batch='separate-batch',instance_id='uid\n2026-10-26T14:00:00Z'))
    self.assertIn('human start and end are not filled automatically',v['text']);self.assertIn('RAW COMPONENT',v['text'])
