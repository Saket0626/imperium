"""Real local HTTP + actual app.js; injected disposable sources, never sends."""
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import Mock
from tests import test_web_chat as helpers
from tests.test_chat_start import _DRIVER
from tests.test_contact_drafts import SOURCE,ID

class DraftHTTPTests(unittest.TestCase):
    setUp=helpers.ChatHTTPTests.setUp
    tearDown=helpers.ChatHTTPTests.tearDown
    post=helpers.ChatHTTPTests.post
    def bind(self,n=1):
        r=self.server.uploads.store.admit('00000000-0000-4000-8000-%012d'%n,'Synthetic.txt',SOURCE,True,True)
        self.predictor.complete=Mock(side_effect=AssertionError('model must not run'))
        p=self.post({'cmd':'contact-preview','id':r['id'],'kind':'text'})[1]
        b=self.post({'cmd':'contact-bind','id':r['id'],'kind':'text','review_id':p['review_id'],'index':0,'human_selected':True,'acknowledged':True})[1]
        return r,p,b
    def test_closed_protected_routes_and_exact_local_user_draft(self):
        r,p,b=self.bind();request={'cmd':'local-draft','id':r['id'],'kind':'text','binding_id':b['binding_id'],'body':'My exact message.\nTo: other@example.com is just body text.'}
        self.assertEqual(self.post(dict(request,to='injected@example.com'))[0],400)
        self.assertEqual(self.post(request,token='wrong')[0],403)
        out=self.post(request)[1];self.assertEqual((out['status'],out['body'],out['to_claim']),('local-draft',request['body'],'prof@example.com'))
        self.assertFalse(out['account_write']);self.assertFalse(out['send_capable']);self.assertFalse(out['contact_verified']);self.assertEqual(out['effects'],[])
        self.predictor.complete.assert_not_called();self.assertEqual(self.server.companion._history,[])
        for change in [{'source_id':r['source_id']},{'index':True},{'address':'other@example.com'}]:
            q={'cmd':'contact-bind','id':r['id'],'kind':'text','review_id':p['review_id'],'index':0,'human_selected':True,'acknowledged':True};q.update(change)
            self.assertEqual(self.post(q)[0],400)
    def test_stop_clear_forget_prepare_cancel_binding_and_no_draft_fallback(self):
        for n,cmd in enumerate(['model-stop','chat-clear','attachment-forget','attachment-prepare'],1):
            r,p,b=self.bind(n)
            self.post({'cmd':cmd,**({'id':r['id']} if cmd=='attachment-forget' else {'basename':'New.txt'} if cmd=='attachment-prepare' else {})})
            out=self.post({'cmd':'local-draft','id':r['id'],'kind':'text','binding_id':b['binding_id'],'body':'UNPUBLISHED_BODY'})[1]
            self.assertEqual(out['status'],'rejected');self.assertNotIn('UNPUBLISHED_BODY',json.dumps(out));self.assertIsNone(self.server.uploads.contacts._binding)
    def test_new_text_turn_invalidates_binding_and_kind_cannot_substitute_profile(self):
        r,p,b=self.bind();self.post({'cmd':'attachment-answer','id':r['id'],'question':'New reading'})
        out=self.post({'cmd':'local-draft','id':r['id'],'kind':'text','binding_id':b['binding_id'],'body':'Message'})[1];self.assertEqual(out['status'],'rejected')
        for kind in ['calendar','canvas','message']:
            self.assertEqual(self.post({'cmd':'contact-preview','id':r['id'],'kind':kind})[1]['status'],'rejected')

    def test_existing_scalar_carrier_bound_is_not_silently_relaxed(self):
        r,_,b=self.bind();body={'cmd':'local-draft','id':r['id'],'kind':'text','binding_id':b['binding_id'],'body':'x'*2048}
        self.assertEqual(self.post(body)[0],400)  # Existing JSON scalar cap:1024 decoded characters.
        body['body']='é'*1024
        out=self.post(body)[1];self.assertEqual(out['status'],'local-draft');self.assertEqual(len(out['body'].encode()),2048)
        self.predictor.complete.assert_not_called();self.assertEqual(self.server.broker.effects(),[])

    def test_complete_selected_gmail_body_uses_body_citations_without_inference(self):
        from tests.test_source_links import snapshot
        raw=snapshot('Source body claim:\nbodycontact@example.com\nNot identity verification.',True).content.decode()
        r=self.server.uploads.messages.admit('00000000-0000-4000-8000-000000000099','Synthetic.json',[raw],True,True)
        self.predictor.complete=Mock(side_effect=AssertionError('no AI'))
        p=self.post({'cmd':'contact-preview','id':r['id'],'kind':'message'})[1]
        self.assertEqual(p['candidates'][0]['citation']['basis'],'gmail-decoded-part-v1')
        b=self.post({'cmd':'contact-bind','id':r['id'],'kind':'message','review_id':p['review_id'],'index':0,'human_selected':True,'acknowledged':True})[1]
        out=self.post({'cmd':'local-draft','id':r['id'],'kind':'message','binding_id':b['binding_id'],'body':'User message'})[1]
        self.assertEqual(out['to_claim'],'bodycontact@example.com');self.assertEqual(out['candidate']['provenance'],'message-body-claimed')
        self.predictor.complete.assert_not_called();self.assertEqual(self.server.broker.effects(),[])

SCRIPT=_DRIVER.split('(async()=>{')[0].replace('createElement(){return new El();}', 'createElement(tag){const e=new El();e.tag=tag;return e;}')+r'''
const walk=n=>[n,...n.children.flatMap(walk)];
(async()=>{
 const uid='00000000-0000-4000-8000-000000000001',sha='a'.repeat(64),source={source_id:'selected:'+uid,revision:'selected-text-v1',sha256:sha,grant_generation:1,store_epoch:'epoch'};
 const row={id:uid,filename:'Synthetic.txt',kind:'text',eligible:true,source_id:source.source_id,sha256:sha};
 const candidate={candidate_index:0,address_claim:'prof@example.com',quote:'prof@example.com',citation:{source_id:source.source_id,revision:source.revision,sha256:sha,grant_generation:1,start:0,end:16,offset_basis:'utf8-bytes'},complete_plain_context:'prof@example.com',context_coverage:'complete supplied plain unit',role:'unclassified address text; not verified instructor or recipient',provenance:'selected-text-claimed',contact_verified:false};
 const common={source,attachment:{...row,status:'attachment-stored'},contact_verified:false,send_capable:false,schedule_eligible:false,time:null,account_write:false,effects:[]};
 const preview={...common,status:'source-contact-evidence',profile:'literal-ascii-contact-evidence-v1',recipient_bound:false,review_id:uid,candidates:[candidate],examined_tokens:1,omitted_tokens:0};
 const bound={...common,status:'contact-bound',profile:'local-contact-binding-v1',binding_id:'00000000-0000-4000-8000-000000000002',candidate};
 async function page(pv=preview){const p=await boot();p.run('selectAttachment('+JSON.stringify(row)+')');p.handlers['contact-preview']=()=>pv;p.handlers['contact-bind']=()=>bound;p.get('chat-text').value='show contact addresses';await p.run('sendChat({preventDefault(){}})');return p;}
 async function bind(p){const buttons=walk(p.get('chat-transcript')).filter(n=>n.tag==='button'&&n.textContent==='Use this address for a local draft');await buttons[0].listeners.click();}
 const p=await page();await bind(p);p.handlers['local-draft']=req=>({...common,status:'local-draft',profile:'local-user-text-draft-v1',binding_id:bound.binding_id,candidate,to_claim:candidate.quote,subject:null,body:req.body,body_origin:'exact user-supplied text; no model or tutor context'});
 p.get('chat-text').value='draft email: My <b>exact</b> user message';await p.run('sendChat({preventDefault(){}})');
 const good=p.get('chat-transcript').textContent,commands=p.calls.map(c=>c.cmd),anchors=walk(p.get('chat-transcript')).filter(n=>n.tag==='a').length;
 const bad=[];
 for(const change of [x=>x.candidates[0].citation.sha256='b'.repeat(64),x=>x.candidates.push({...candidate,candidate_index:1,contact_verified:true}),x=>x.source.store_epoch='\ud800',x=>x.candidates[0].complete_plain_context='\ud800prof@example.com']){
  const v=JSON.parse(JSON.stringify(preview));change(v);const q=await page(v);bad.push(q.get('chat-transcript').textContent);
 }
 const late=[];
 for(const action of ['clearChat()','stopModel()','forgetAttachment(activeAttachment)','selectAttachment({...activeAttachment,eligible:true})']){
  const q=await page(),hold=deferred();q.handlers['contact-bind']=()=>hold.promise;const buttons=walk(q.get('chat-transcript')).filter(n=>n.tag==='button'&&n.textContent==='Use this address for a local draft');const pending=buttons[0].listeners.click();await flush();await q.run(action);hold.resolve(bound);await pending;late.push(q.run('contactBinding'));
 }
 const empty=await page();await bind(empty);empty.run('modelState="ready"');empty.handlers['local-draft']=()=>({status:'rejected',reason:'contact-body'});empty.get('chat-text').value='draft email:';await empty.run('sendChat({preventDefault(){}})');
 const unbound=await page();unbound.run('modelState="ready"');unbound.get('chat-text').value='draft email:';await unbound.run('sendChat({preventDefault(){}})');
 process.stdout.write(JSON.stringify({good,commands,anchors,bad,late,emptyCommands:empty.calls.map(c=>c.cmd),emptyText:empty.get('chat-transcript').textContent,unboundCommands:unbound.calls.map(c=>c.cmd)}));
})().catch(e=>{process.stderr.write(e.stack);process.exitCode=1;});
'''
class DraftDOMTests(unittest.TestCase):
    def test_actual_onechat_claim_binding_userbody_no_model_and_stale_witnesses(self):
        r=subprocess.run(['node','-e',SCRIPT,str(Path(__file__).resolve().parents[1]/'ui/app.js')],capture_output=True,text=True,timeout=20)
        self.assertEqual(r.returncode,0,r.stderr);v=json.loads(r.stdout)
        self.assertIn('My <b>exact</b> user message',v['good']);self.assertIn('LOCAL DRAFT PREVIEW',v['good']);self.assertIn('UNVERIFIED',v['good'])
        self.assertEqual(v['commands'],['model-status','contact-preview','contact-bind','local-draft']);self.assertEqual(v['anchors'],0)
        for text in v['bad']:self.assertNotIn('prof@example.com',text)
        self.assertEqual(v['late'],[None]*4)
        self.assertEqual(v['emptyCommands'],['model-status','contact-preview','contact-bind','local-draft'])
        self.assertIn('Use a nonblank body',v['emptyText'])
        self.assertEqual(v['unboundCommands'],['model-status','contact-preview'])
