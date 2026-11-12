"""Actual one-chat JS chooser and quote validators using real server packets."""
import json,subprocess,unittest
from pathlib import Path
from tests import test_canvas_quote_request as core
from tests.test_canvas_course_uploads import wrapper
from tests.test_chat_start import _DRIVER

SCRIPT=_DRIVER.split('(async()=>{')[0].replace('TextEncoder,JSON','crypto:{subtle:require("node:crypto").webcrypto.subtle},TextEncoder,JSON')+r'''
(async()=>{
 const f=JSON.parse(process.argv[2]);
 function all(e){return [e,...e.children.flatMap(all)];}
 function button(p,text){const b=all(p.get('chat-transcript')).find(e=>e.listeners.click && e.textContent.startsWith(text));if(!b)throw Error('missing button '+text);return b;}
 async function ready(){
  const p=await boot();p.run('modelState="stopped";activeAttachment='+JSON.stringify(f.roster)+';courseFlow='+JSON.stringify({choice_id:f.choice.choice_id,source:f.choice.source,row:f.choice.course,selected:f.course}));
  p.handlers['canvas-instructors-preview']=()=>f.instructors;p.handlers['contact-preview']=()=>f.contacts;p.handlers['contact-bind']=()=>f.bound;
  p.get('chat-text').value='show instructors';await p.run('sendChat({preventDefault(){}})');await button(p,'teacher@example.test').listeners.click();
  p.handlers['attachment-list']=()=>({status:'attachments',items:[f.wording],truncated:false});
  await button(p,'Choose a saved text').listeners.click();return p;
 }
 async function choose(p){await button(p,'Use '+f.wording.filename+' for email wording').listeners.click();}
 async function send(p){p.get('chat-text').value='quote email: '+f.purpose;await p.run('sendChat({preventDefault(){}})');}
 const p=await ready();const before=p.run('contactBinding');await choose(p);p.handlers['local-quote-draft']=()=>f.quote;await send(p);
 const late=await ready();await choose(late);const held=deferred();late.handlers['local-quote-draft']=()=>held.promise;
 late.get('chat-text').value='quote email: '+f.purpose;const pending=late.run('sendChat({preventDefault(){}})');await flush();await late.run('clearChat()');held.resolve(f.quote);await pending;
 const bad=[];
 for(const change of [v=>v.course_source.grant_generation++,v=>v.recipient.course_choice_id='old',v=>v.recipient.candidate.quote='FORGED@example.test',v=>v.wording.evidence[0].quote+='CROPPED',v=>v.send_capable=true]){
  const q=await ready();await choose(q);const value=JSON.parse(JSON.stringify(f.quote));change(value);q.handlers['local-quote-draft']=()=>value;await send(q);bad.push(q.get('chat-transcript').textContent);
 }
 const ordinary=await ready();ordinary.run('selectAttachment('+JSON.stringify(f.wording)+')');
 const abandoned=await ready(),oldButton=button(abandoned,'Use '+f.wording.filename+' for email wording');await abandoned.run('clearChat()');await oldButton.listeners.click();
 const model=await ready();await choose(model);model.get('chat-text').value='compose email: Explain';await model.run('sendChat({preventDefault(){}})');
 process.stdout.write(JSON.stringify({text:p.get('chat-transcript').textContent,calls:p.calls,before,binding:p.run('contactBinding'),late:late.get('chat-transcript').textContent,lateBinding:late.run('contactBinding'),bad,ordinary:ordinary.run('[courseFlow,contactBinding]'),abandoned:abandoned.run('[courseFlow,contactBinding]'),modelCalls:model.calls}));
})().catch(e=>{process.stderr.write(e.stack);process.exitCode=1;});
'''

class CanvasQuoteUITests(unittest.TestCase):
    def packets(self):
        h=core.CanvasQuoteTests();h.setUp()
        try:
            wording=h.upload('text',core.SOURCE.encode());choice=h.choose();roster=h.upload('canvas-roster',wrapper())
            instructors=h.s.instructor_preview(roster['id'],choice['choice_id']);contacts=h.s.contact_preview(roster['id'],'canvas-roster')
            bound=h.s.contact_bind(roster['id'],'canvas-roster',contacts['review_id'],0,True,True)
            purpose='Explain the complete problem.';quote=h.s.quoted_draft(wording['id'],roster['id'],'canvas-roster',bound['binding_id'],purpose)
            return dict(wording=wording,course=h.course,choice=choice,roster=roster,instructors=instructors,contacts=contacts,bound=bound,purpose=purpose,quote=quote)
        finally:h.doCleanups()
    def test_explicit_chooser_full_quote_and_three_source_authority_late_clear_refusals(self):
        p=Path(__file__).resolve().parents[1]/'ui/app.js'
        r=subprocess.run(['node','-e',SCRIPT,str(p),json.dumps(self.packets())],capture_output=True,text=True,timeout=15)
        self.assertEqual(r.returncode,0,r.stderr);out=json.loads(r.stdout)
        self.assertIsNone(out['before']);self.assertEqual(out['binding']['kind'],'canvas-roster')
        self.assertIn(core.SOURCE,out['text']);self.assertIn('LOCAL QUOTED REQUEST',out['text'])
        self.assertIn('Tutoring conversation not included',out['text']);self.assertIn('Supplied filenames do not verify',out['text'])
        self.assertEqual([x['cmd'] for x in out['calls']].count('local-quote-draft'),1)
        for text in out['bad']+[out['late']]:self.assertNotIn(core.SOURCE,text);self.assertNotIn('LOCAL QUOTED REQUEST',text)
        self.assertIsNone(out['lateBinding']);self.assertEqual(out['ordinary'],[None,None]);self.assertEqual(out['abandoned'],[None,None])
        self.assertNotIn('local-model-draft',[x['cmd'] for x in out['modelCalls']])

if __name__=='__main__':unittest.main()
