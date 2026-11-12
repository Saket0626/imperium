"""Real page script in DOM doubles. Typed review uses no model chat route."""
import json
from pathlib import Path
import subprocess
import unittest
from tests.test_chat_start import _DRIVER

SCRIPT=_DRIVER.split('(async()=>{')[0]+r'''
(async()=>{
 const candidate={title:'Synthetic essay',role:'assignment-due',quote:'Synthetic essay due Friday.',time_text:'Friday'};
 const batch={status:'candidates-only',attachment:{id:'selected'},batch_id:'batch',candidates:[candidate]};
 const drafting={status:'review-drafting',draft_id:'draft',version:0,quote:candidate.quote,suggested_labels:candidate,question:'What title?',human:{}};
 const preview={...drafting,status:'review-preview',version:1,question:'Confirm review?',human:{title:'Reviewed essay',role:'assignment-due',applicability:'unknown',signup:'unknown',time_form:'unresolved',date:null,start:null,end:null,earliest:null,deadline:null,minutes:null,priority:1,state:'open'},normalized:{schedule_eligible:false,ineligible_reasons:['time-unresolved']}};
 async function ready(){const p=await boot();p.run('selectAttachment({id:"selected",filename:"synthetic.txt",eligible:true})');p.run('renderAttachmentCandidates('+JSON.stringify(batch)+',"synthetic.txt")');p.handlers['plan-review-open']=()=>drafting;return p;}
 const normal=await ready();normal.get('chat-text').value='review candidate 1';await normal.run('sendChat({preventDefault(){}})');
 normal.handlers['plan-review-message']=()=>preview;normal.get('chat-text').value='keep unresolved';await normal.run('sendChat({preventDefault(){}})');
 const shown=normal.get('chat-transcript').textContent;
 normal.handlers['review-inspect']=()=>({items:[{id:'keep',forgotten:0},{id:'forgotten',forgotten:1}],truncated:true});
 normal.handlers['review-read']=()=>({rows:[],omitted:[{id:'keep',reason:'source-or-grant-stale'}]});
 normal.run('modelState="failed"');normal.get('chat-text').value='show reviewed planning';await normal.run('sendChat({preventDefault(){}})');
 const inspection=normal.get('chat-transcript').textContent;
 normal.handlers['reviewed-day-plan']=()=>({status:'answered',tool:'day.reviewed',authority:'read-only-tools',reply:'Synthetic read-only plan; nothing executed.',data:{effects:[]}});
 normal.get('chat-text').value='plan reviewed inputs';await normal.run('sendChat({preventDefault(){}})');
 normal.handlers['plan-review-message']=()=>({...preview,status:'review-admitted',written:true,question:'Saved reviewed input.',receipt:{schedule_eligible:false}});
 normal.get('chat-text').value='confirm review';await normal.run('sendChat({preventDefault(){}})');
 const lateOpen=await ready(),openHeld=deferred();lateOpen.handlers['plan-review-open']=()=>openHeld.promise;
 const op=lateOpen.run('openPlanningReview(planningBatch,0)');await flush();await lateOpen.run('clearChat()');openHeld.resolve(drafting);await op;
 const lateMessage=await ready(),messageHeld=deferred();await lateMessage.run('openPlanningReview(planningBatch,0)');
 lateMessage.handlers['plan-review-message']=()=>messageHeld.promise;
 lateMessage.get('chat-text').value='keep unresolved';const mp=lateMessage.run('sendChat({preventDefault(){}})');await flush();await lateMessage.run('clearChat()');messageHeld.resolve({...preview,quote:'STALE_REVIEW_SENTINEL'});await mp;
 const oldButton=await ready();oldButton.run('oldBatch=planningBatch');oldButton.run('renderAttachmentCandidates('+JSON.stringify({...batch,batch_id:'new-batch'})+',"synthetic.txt")');await oldButton.run('openPlanningReview(oldBatch,0)');
 process.stdout.write(JSON.stringify({normal:{commands:normal.calls.map(x=>x.cmd),bodies:normal.calls.filter(x=>x.cmd==='plan-review-message'),shown,inspection,readBody:normal.calls.find(x=>x.cmd==='review-read'),draft:normal.run('planningDraft'),text:normal.get('chat-transcript').textContent},lateOpen:{draft:lateOpen.run('planningDraft'),text:lateOpen.get('chat-transcript').textContent},lateMessage:{draft:lateMessage.run('planningDraft'),text:lateMessage.get('chat-transcript').textContent,commands:lateMessage.calls.map(x=>x.cmd)},oldButton:oldButton.calls.map(x=>x.cmd)}));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
'''

class ReviewChatUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        script=Path(__file__).resolve().parents[1]/'ui'/'app.js'
        result=subprocess.run(['node','-e',SCRIPT,str(script)],capture_output=True,text=True,timeout=10)
        if result.returncode:raise AssertionError(result.stderr)
        if not result.stdout:raise AssertionError('unsettled review scenario')
        cls.report=json.loads(result.stdout)

    def test_review_is_one_chat_with_visible_preview_and_no_inference(self):
        report=self.report['normal']
        self.assertEqual(report['commands'],['model-status','plan-review-open','plan-review-message','review-inspect','review-read','reviewed-day-plan','plan-review-message'])
        self.assertIn('Nothing saved yet',report['shown'])
        self.assertIn('Title: Reviewed essay',report['shown'])
        self.assertIn('Time: not resolved',report['shown'])
        self.assertIn('Kept out of timed planning',report['shown'])
        self.assertEqual(report['readBody']['ids'],['keep'])
        self.assertIn('first 50 metadata records',report['inspection'])
        self.assertIn('unavailable or have lost their source permission',report['inspection'])
        self.assertNotIn('human',report['bodies'][0])
        self.assertEqual(report['bodies'][0]['version'],0)
        self.assertEqual(report['bodies'][1]['version'],1)
        self.assertIsNone(report['draft'])
        self.assertIn('No work submitted or completed',report['text'])
        self.assertIn('Synthetic read-only plan',report['text'])
        self.assertIn('review still in progress has not been saved',report['text'])

    def test_clear_discards_late_open_and_message_and_old_candidate_click(self):
        self.assertIsNone(self.report['lateOpen']['draft'])
        self.assertNotIn('Synthetic essay due Friday.',self.report['lateOpen']['text'])
        self.assertIsNone(self.report['lateMessage']['draft'])
        self.assertNotIn('STALE_REVIEW_SENTINEL',self.report['lateMessage']['text'])
        self.assertIn('plan-review-cancel',self.report['lateMessage']['commands'])
        self.assertEqual(self.report['oldButton'],['model-status'])
