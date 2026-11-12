"""Actual chat script: Canvas preview and explicit draft routing without inference."""
import hashlib
import json
from pathlib import Path
import subprocess
import unittest

from imperium.broker import SourceSnapshot
from imperium.canvas_assignment import decode_canvas_assignment
from imperium.canvas_citation import canvas_field_evidence
from tests.test_chat_start import _DRIVER


SCRIPT=_DRIVER.split('(async()=>{')[0]+r'''
(async()=>{
 const response=JSON.parse(process.argv[2]);
 const p=await boot();p.run('modelState="failed";activeAttachment={id:"canvas-id",filename:"Synthetic.json",kind:"canvas"}');
 p.handlers['canvas-preview']=()=>response;
 p.handlers['canvas-review-open']=()=>({status:'review-drafting',draft_id:'synthetic-draft',version:0,
  question:'What title should I use?',quote:response.assignment.name,next_field:'title',
  suggested_labels:{title:response.assignment.name,role:'assignment-due'},canvas:response.review_evidence});
 for(const query of ['show this assignment','find obligations in this text','review this assignment']) {
   p.get('chat-text').value=query;await p.run('sendChat({preventDefault(){}})');
 }
 const text=p.get('chat-transcript').textContent;
 p.handlers['canvas-list']=()=>({status:'attachments',items:[]});
 p.get('chat-text').value='show saved assignments';await p.run('sendChat({preventDefault(){}})');
 const late=await boot(),held=deferred();late.run('modelState="failed";activeAttachment={id:"canvas-id",filename:"Synthetic.json",kind:"canvas"}');
 late.handlers['canvas-preview']=()=>held.promise;late.get('chat-text').value='show this assignment';
 const pending=late.run('sendChat({preventDefault(){}})');await flush();await late.run('clearChat()');held.resolve(response);await pending;
 const invalid=await boot();invalid.run('modelState="failed";activeAttachment={id:"canvas-id",filename:"Synthetic.json",kind:"canvas"}');
 invalid.handlers['canvas-preview']=()=>({...response,schedule_eligible:true,assignment:{...response.assignment,name:'INVALID_SENTINEL'}});
 invalid.get('chat-text').value='show this assignment';await invalid.run('sendChat({preventDefault(){}})');
 const commit=await boot();commit.run('pendingAttachment={basename:"Synthetic.json",chunks:["SYNTHETIC BYTES"],kind:"canvas"}');
 commit.handlers['canvas-prepare']=()=>({status:'attachment-prepared',id:'canvas-id',filename:'Synthetic.json',kind:'canvas'});
 commit.handlers[undefined]=()=>({status:'attachment-stored',id:'canvas-id',filename:'Synthetic.json',kind:'canvas',eligible:true});
 await commit.run('confirmAttachment()');
 const absent=await boot();absent.get('chat-text').value='show this assignment';await absent.run('sendChat({preventDefault(){}})');
 process.stdout.write(JSON.stringify({calls:p.calls,text,late:late.get('chat-transcript').textContent,invalid:invalid.get('chat-transcript').textContent,commit:{calls:commit.calls,selected:commit.run('activeAttachment'),status:commit.get('attachment-status').textContent},absent:{calls:absent.calls,text:absent.get('chat-transcript').textContent}}));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
'''


class CanvasChatUITests(unittest.TestCase):
    def test_preview_and_planning_request_open_draft_and_late_clear_discards(self):
        root=Path(__file__).resolve().parents[1]
        raw=(root/'fixtures/canvas-assignment.json').read_bytes()
        identity='11111111-1111-4111-8111-111111111111'
        source=SourceSnapshot('canvas:'+identity,raw,'selected-canvas-assignment-v1',hashlib.sha256(raw).hexdigest(),
                              'canvas-upload:'+identity,1,'synthetic-epoch')
        payload=decode_canvas_assignment(raw)
        payload['source']={'source_id':source.source_id,'revision':source.revision,'sha256':source.sha256,
                           'grant_generation':1,'store_epoch':'synthetic-epoch'}
        payload['field_citations']={pointer:canvas_field_evidence(source,pointer)['citation'] for pointer in payload['fields']}
        from imperium.canvas_review_evidence import build_canvas_review_evidence
        payload['review_evidence']=build_canvas_review_evidence(source)['evidence']
        result=subprocess.run(['node','-e',SCRIPT,str(root/'ui/app.js'),json.dumps(payload)],capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)
        report=json.loads(result.stdout)
        self.assertEqual([x['cmd'] for x in report['calls']],['model-status','canvas-preview','canvas-preview','canvas-review-open','canvas-list'])
        self.assertIn('9007199254740993',report['text'])
        self.assertIn('2031-07-15T11:00:00-05:00',report['text'])
        self.assertIn('requesting student, enrollment, applicable deadline and freshness are unverified',report['text'])
        self.assertIn('What title should I use?',report['text'])
        self.assertIn('name quote alone is not deadline evidence',report['text'])
        self.assertNotIn('SYNTHETIC-PRIVATE-GRADE',report['text'])
        self.assertNotIn('coastal-ecology',report['late'])
        self.assertNotIn('INVALID_SENTINEL',report['invalid'])
        self.assertIn('preview was not available',report['invalid'])
        self.assertEqual(report['commit']['selected'],{'id':'canvas-id','filename':'Synthetic.json','kind':'canvas'})
        self.assertEqual([x.get('cmd') for x in report['commit']['calls']],['model-status','canvas-prepare',None])
        self.assertTrue(report['commit']['calls'][-1]['acknowledged'])
        self.assertEqual([x['cmd'] for x in report['absent']['calls']],['model-status'])
        self.assertIn('Attach an assignment snapshot',report['absent']['text'])


if __name__=='__main__':unittest.main()
