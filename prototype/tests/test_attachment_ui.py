"""Actual browser scripts in isolated DOM doubles; synthetic byte arrays only."""
import json
from pathlib import Path
import subprocess
import unittest
from tests.test_chat_start import _DRIVER

BASE=_DRIVER.split('(async()=>{')[0].replace('TextEncoder,JSON','TextEncoder,TextDecoder,JSON').replace('calls.push(b);','calls.push({...b,_url:url});')
SCRIPT=BASE+r'''
(async()=>{
 async function page(){const p=await boot();p.run(fs.readFileSync(process.argv[2],'utf8'));return p;}
 function file(p){p.run('attachmentFile.files=[{name:"synthetic.txt",size:25,arrayBuffer:async()=>new TextEncoder().encode("Synthetic essay due Friday.").buffer}]');}
 const receipt={status:'attachment-stored',id:'synthetic-id',filename:'synthetic.txt',eligible:true};
 const prepared={status:'attachment-prepared',id:'synthetic-id',filename:'synthetic.txt'};
 const normal=await page();file(normal);await normal.run('chooseAttachment()');
 const before=normal.calls.slice();normal.handlers['attachment-prepare']=()=>prepared;
 normal.handlers[undefined]=()=>receipt;await normal.run('confirmAttachment()');
 normal.run('modelState="ready"');normal.handlers['attachment-answer']=()=>({status:'answered-from-source',quote:'Synthetic essay due Friday.',answer:'UNVERIFIED_FREE_PROSE'});
 normal.get('chat-text').value='When is the synthetic essay due?';await normal.run('sendChat({preventDefault(){}})');
 const entries=normal.get('chat-transcript').children;const bubble=entries[entries.length-1].children[1].textContent;
 const forgotten=normal.get('chat-transcript').textContent;
 normal.handlers['attachment-forget']=()=>({status:'attachment-forgotten',purge:'not-run'});
 await normal.run('forgetAttachment(activeAttachment)');
 const cancel=await page(),held=deferred();file(cancel);await cancel.run('chooseAttachment()');
 cancel.handlers['attachment-prepare']=()=>held.promise;
 const cp=cancel.run('confirmAttachment()');await flush();await cancel.run('clearChat()');held.resolve(prepared);await cp;
 const commit=await page(),bodyHeld=deferred();file(commit);await commit.run('chooseAttachment()');
 commit.handlers['attachment-prepare']=()=>prepared;commit.handlers[undefined]=()=>bodyHeld.promise;
 const up=commit.run('confirmAttachment()');await flush();await commit.run('clearChat()');bodyHeld.resolve(receipt);await up;
 const read=await page(),bytesHeld=deferred();read.run('attachmentFile.files=[{name:"synthetic.txt",size:25,arrayBuffer:()=>new Promise(r=>globalResolve=r)}]');
 const rp=read.run('chooseAttachment()');await flush();await read.run('clearChat()');read.run('globalResolve(new TextEncoder().encode("Synthetic essay.").buffer)');await rp;
 const cand=await page();cand.run('modelState="ready";selectAttachment({id:"selected",filename:"selected.txt",eligible:true})');
 cand.handlers['attachment-candidates']=()=>({status:'candidates-only',candidates:[{title:'Synthetic exam',role:'exam-sitting',time_text:'Friday',quote:'Synthetic exam Friday; signup not confirmed.'}],complete_source:'Synthetic exam Friday; signup not confirmed.'});
 cand.get('chat-text').value='find obligations in this text';await cand.run('sendChat({preventDefault(){}})');
 cand.get('chat-text').value='find obligations in this text';await cand.run('sendChat({preventDefault(){}})');
 const candLate=await page(),candidateHeld=deferred();candLate.run('modelState="ready";selectAttachment({id:"selected",filename:"selected.txt",eligible:true})');
 candLate.handlers['attachment-candidates']=()=>candidateHeld.promise;
 candLate.get('chat-text').value='find obligations in this text';const cap=candLate.run('sendChat({preventDefault(){}})');await flush();await candLate.run('clearChat()');candidateHeld.resolve({status:'candidates-only',candidates:[{title:'STALE_CANDIDATE',role:'exam-sitting',time_text:null,quote:'STALE_QUOTE'}]});await cap;
 const noSelection=await page();noSelection.get('chat-text').value='find obligations in this text';await noSelection.run('sendChat({preventDefault(){}})');
 const race=await page(),forgetHeld=deferred();race.run('selectAttachment({id:"old",filename:"old.txt",eligible:true})');
 race.handlers['attachment-forget']=()=>forgetHeld.promise;
 const fp=race.run('forgetAttachment(activeAttachment)');await flush();
 race.run('selectAttachment({id:"other",filename:"other.txt",eligible:true})');
 const during=race.run('activeAttachment.id');forgetHeld.resolve({status:'attachment-forgotten'});await fp;
 const detach=await page(),detachHeld=deferred();detach.run('selectAttachment({id:"old",filename:"old.txt",eligible:true})');
 detach.handlers['attachment-forget']=()=>detachHeld.promise;
 const dp=detach.run('forgetAttachment(activeAttachment)');await flush();
 detach.get('attachment-detach').listeners.click();detachHeld.resolve({status:'attachment-forgotten'});await dp;
 const raceReport={during,busy:race.run('attachmentBusy'),active:race.run('activeAttachment'),detachBusy:detach.run('attachmentBusy'),detachActive:detach.run('activeAttachment')};
 const cmds=p=>p.calls.map(x=>x.cmd||'upload-body');
 process.stdout.write(JSON.stringify({candidate:{calls:cmds(cand),text:cand.get("chat-transcript").textContent,late:candLate.get("chat-transcript").textContent,unselectedCalls:cmds(noSelection)},race:raceReport,before:before.map(x=>x.cmd),normal:cmds(normal),upload:normal.calls.find(x=>x._url==='/api/selected-text'),bubble,forgotten,afterForget:{active:normal.run('activeAttachment'),text:normal.get('chat-transcript').textContent},cancel:{calls:cmds(cancel),active:cancel.run('activeAttachment'),pending:cancel.run('pendingAttachment')},commit:{calls:cmds(commit),active:commit.run('activeAttachment'),text:commit.get('chat-transcript').textContent},read:{calls:cmds(read),pending:read.run('pendingAttachment'),hidden:read.get('attachment-review').hidden}}));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
'''


class AttachmentUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ui=Path(__file__).resolve().parents[1]/'ui'
        result=subprocess.run(['node','-e',SCRIPT,str(ui/'app.js'),str(ui/'selected-text.js')],capture_output=True,text=True,timeout=10)
        if result.returncode:raise AssertionError(result.stderr)
        if not result.stdout:raise AssertionError('unsettled UI scenario')
        cls.report=json.loads(result.stdout)
    def test_selection_only_is_not_upload_acknowledgement(self):
        self.assertEqual(self.report['before'],['model-status'])
        upload=self.report['upload']
        self.assertTrue(upload['acknowledged']);self.assertTrue(upload['human_selected'])
        self.assertEqual(upload['chunks'],['Synthetic essay due Friday.'])
        self.assertEqual(upload['_url'],'/api/selected-text')
    def test_selected_source_does_not_use_generic_history_or_free_prose_as_fact(self):
        self.assertIn('attachment-answer',self.report['normal'])
        self.assertNotIn('agent-chat',self.report['normal'])
        self.assertIn('Synthetic essay due Friday.',self.report['bubble'])
        self.assertNotIn('UNVERIFIED_FREE_PROSE',self.report['bubble'])
        self.assertIsNone(self.report['afterForget']['active'])
        self.assertNotIn('Synthetic essay due Friday.',self.report['afterForget']['text'])
        self.assertIn('not purged',self.report['afterForget']['text'])
    def test_clear_during_prepare_blocks_body_and_late_commit_does_not_attach(self):
        self.assertNotIn('upload-body',self.report['cancel']['calls'])
        self.assertIsNone(self.report['cancel']['active']);self.assertIsNone(self.report['cancel']['pending'])
        self.assertIn('upload-body',self.report['commit']['calls'])
        self.assertIsNone(self.report['commit']['active'])
        self.assertNotIn('synthetic.txt',self.report['commit']['text'])
    def test_clear_during_local_read_cannot_resurrect_disclosure(self):
        self.assertEqual(self.report['read']['calls'],['model-status','chat-clear'])
        self.assertIsNone(self.report['read']['pending']);self.assertTrue(self.report['read']['hidden'])

    def test_switch_or_detach_during_forget_cannot_strand_composer(self):
        race=self.report['race']
        self.assertEqual(race['during'],'old')
        self.assertFalse(race['busy']);self.assertIsNone(race['active'])
        self.assertFalse(race['detachBusy']);self.assertIsNone(race['detachActive'])

    def test_candidates_stay_unverified_without_write_or_history_and_late_clear_discards(self):
        candidate=self.report['candidate']
        self.assertEqual(candidate['calls'],['model-status','attachment-candidates','attachment-candidates'])
        self.assertIn('signup not confirmed',candidate['text'])
        self.assertIn('Nothing added to your schedule',candidate['text'])
        self.assertIn('still need review',candidate['text'])
        self.assertNotIn('STALE_',candidate['late'])
        self.assertEqual(candidate['unselectedCalls'],['model-status'])
