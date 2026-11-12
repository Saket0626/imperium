"""Actual app.js one-chat recipient/source chooser; no model or browser account."""
import json
from pathlib import Path
import subprocess
import unittest
from tests.test_model_draft_chat import SCRIPT as BASE

SCRIPT=BASE.split(' const p=await ready();')[0]+r'''
 const wordingRow={...row,id:'00000000-0000-4000-8000-000000000003',filename:'SIMULATED Homework without address.txt',source_id:'selected:00000000-0000-4000-8000-000000000003',sha256:'c'.repeat(64)};
 const otherResult={...result,attachment:{...wordingRow,status:'attachment-stored'},wording:{...wording,evidence:[{unit_id:'u0',quote:'Unrelated homework statement.',citation:{source_id:wordingRow.source_id,sha256:wordingRow.sha256,revision:'selected-text-v1',grant_generation:7,store_epoch:'epoch',start:0,end:29,offset_basis:'utf8-bytes'}}]}};
 otherResult.wording.evidence[0].citation.end=new TextEncoder().encode(otherResult.wording.evidence[0].quote).length;
 const chooseButton=p=>walk(p.get('chat-transcript')).find(x=>x.tag==='button'&&x.textContent==='Choose another saved text for email wording');
 async function list(p,rows=[row,wordingRow]){p.handlers['attachment-list']=()=>({status:'attachments',items:rows,truncated:false});await chooseButton(p).listeners.click();await flush();}
 const wordingButton=p=>walk(p.get('chat-transcript')).find(x=>x.tag==='button'&&x.textContent==='Use '+wordingRow.filename+' for email wording');
 const p=await ready();await list(p);wordingButton(p).listeners.click();const before=p.run('contactBinding');
 p.handlers['local-model-draft']=()=>otherResult;await send(p);
 const request=p.calls.find(x=>x.cmd==='local-model-draft'),good=p.get('chat-transcript').textContent,binding=p.run('contactBinding');
 const malformed=[];
 for(const mutate of [rows=>rows[1].sha256='bad',rows=>rows[1].source_id='selected:wrong',rows=>rows.push({...rows[1]}),rows=>rows[1].filename='PRIVATE_BAD\ud800',rows=>rows[1].eligible='true']){
  const q=await ready(),rows=JSON.parse(JSON.stringify([row,wordingRow]));mutate(rows);await list(q,rows);malformed.push(q.get('chat-transcript').textContent);
 }
 const late=[];
 for(const action of ['clearChat()','stopModel()','forgetAttachment(activeAttachment)','selectAttachment({...activeAttachment,eligible:true})']){
  const q=await ready(),hold=deferred();q.handlers['attachment-list']=()=>hold.promise;await chooseButton(q).listeners.click();await flush();await q.run(action);hold.resolve({status:'attachments',items:[wordingRow],truncated:false});await flush();late.push({text:q.get('chat-transcript').textContent,binding:q.run('contactBinding')});
 }
 const stale=await ready();await list(stale);const old=wordingButton(stale);stale.get('chat-text').value='A different question';await stale.run('sendChat({preventDefault(){}})');old.listeners.click();
 const ordinary=await ready();ordinary.run('selectAttachment('+JSON.stringify(wordingRow)+')');
 const excluded=await ready();await list(excluded,[{...wordingRow,eligible:false}]);
 const excludedButton=walk(excluded.get('chat-transcript')).find(x=>x.tag==='button'&&x.textContent.includes(wordingRow.filename));excludedButton.listeners.click();
 process.stdout.write(JSON.stringify({good,request,before,binding,malformed,late,staleBinding:stale.run('contactBinding'),ordinaryBinding:ordinary.run('contactBinding'),excludedDisabled:excludedButton.disabled,excludedBinding:excluded.run('contactBinding'),commands:p.calls.map(x=>x.cmd)}));
})().catch(e=>{process.stderr.write(e.stack);process.exitCode=1;});
'''

class DraftSourceChooserTests(unittest.TestCase):
    def test_distinct_sources_stale_lists_buttons_and_ordinary_clearing(self):
        root=Path(__file__).resolve().parents[1]
        r=subprocess.run(['node','-e',SCRIPT,str(root/'ui/app.js')],text=True,capture_output=True,timeout=20)
        self.assertEqual(r.returncode,0,r.stderr);o=json.loads(r.stdout)
        self.assertNotEqual(o['request']['wording_id'],o['request']['recipient_id'])
        self.assertEqual(o['request']['recipient_id'],o['before']['id'])
        self.assertEqual(o['binding']['binding_id'],o['before']['binding_id'])
        self.assertIn('To (unverified source claim): prof@example.com',o['good'])
        self.assertIn('Address evidence: Synthetic.txt',o['good']);self.assertIn('Wording evidence: SIMULATED Homework without address.txt',o['good']);self.assertIn('UNVERIFIED model body',o['good']);self.assertIn('Unrelated homework statement.',o['good'])
        self.assertEqual(o['commands'].count('local-model-draft'),1);self.assertNotIn('model-start',o['commands'])
        for text in o['malformed']:self.assertNotIn('Use SIMULATED Homework without address.txt for email wording',text);self.assertNotIn('PRIVATE_BAD',text)
        for late in o['late']:
            self.assertIsNone(late['binding']);self.assertNotIn('Use SIMULATED Homework without address.txt for email wording',late['text'])
        self.assertIsNone(o['staleBinding']);self.assertIsNone(o['ordinaryBinding']);self.assertTrue(o['excludedDisabled']);self.assertIsNone(o['excludedBinding'])
