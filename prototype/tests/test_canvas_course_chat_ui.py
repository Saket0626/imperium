"""Actual app.js with real synthetic server packets, no browser or account."""
import json,subprocess,tempfile,unittest
from pathlib import Path
from unittest.mock import Mock
from imperium.broker import Broker
from imperium.selected_uploads import UploadSession
from tests.test_canvas_course_uploads import chunks,wrapper,resources
from tests.test_chat_start import _DRIVER

SCRIPT=_DRIVER.split('(async()=>{')[0]+r'''
(async()=>{
 const f=JSON.parse(process.argv[2]),p=await boot();
 p.run('modelState="failed";activeAttachment='+JSON.stringify(f.course));
 p.handlers['canvas-courses-preview']=()=>f.preview;p.handlers['canvas-course-choose']=()=>f.choice;
 p.get('chat-text').value='show courses';await p.run('sendChat({preventDefault(){}})');
 p.get('chat-text').value='choose course 2';await p.run('sendChat({preventDefault(){}})');
 p.run('selectAttachment('+JSON.stringify(f.roster)+',true,true)');
 p.handlers['canvas-instructors-preview']=()=>f.instructors;p.handlers['contact-preview']=()=>f.contacts;p.handlers['contact-bind']=()=>f.bound;p.handlers['local-draft']=()=>f.draft;
 p.get('chat-text').value='show instructors';await p.run('sendChat({preventDefault(){}})');
 function all(el){return [el,...el.children.flatMap(all)];}
 const buttons=all(p.get('chat-transcript')).filter(e=>e.textContent.includes('teacher@example.test') && e.listeners.click && !e.children.length);
 if(buttons.length!==1)throw Error('typed contact button missing '+buttons.length);
 await buttons[0].listeners.click();
 p.get('chat-text').value='draft email: My own words about Wednesday.';await p.run('sendChat({preventDefault(){}})');
 const late=await boot(),held=deferred();late.run('activeAttachment='+JSON.stringify(f.course));late.handlers['canvas-courses-preview']=()=>held.promise;
 late.get('chat-text').value='show courses';const pending=late.run('sendChat({preventDefault(){}})');await flush();await late.run('clearChat()');held.resolve(f.preview);await pending;
 const bad=await boot();bad.run('activeAttachment='+JSON.stringify(f.course));bad.handlers['canvas-courses-preview']=()=>({...f.preview,send_capable:true,courses:[{course_id:'71',fields:{name:{state:'value',value:'PRIVATE_INVALID'}},citations:{}}]});
 bad.get('chat-text').value='show courses';await bad.run('sendChat({preventDefault(){}})');
 const cleared=await boot();cleared.run('courseFlow={choice_id:"old"};rosterStaging={parts:["PRIVATE_STAGING"]};clearAttachmentView(false)');
 process.stdout.write(JSON.stringify({calls:p.calls,text:p.get('chat-transcript').textContent,late:late.get('chat-transcript').textContent,bad:bad.get('chat-transcript').textContent,cleared:cleared.run('[courseFlow,rosterStaging]'),binding:p.run('contactBinding')}));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
'''

STAGING=_DRIVER.split('(async()=>{')[0].replace('TextEncoder,JSON','TextEncoder,TextDecoder,JSON')+r'''
(async()=>{
 const f=JSON.parse(process.argv[2]),parts=JSON.parse(process.argv[3]),p=await boot();
 p.run(fs.readFileSync(process.argv[1].replace(/app.js$/,'selected-text.js'),'utf8'));
 p.run('courseFlow='+JSON.stringify({choice_id:f.choice.choice_id,source:f.choice.source,row:f.choice.course,selected:f.course}));
 p.get('canvas-roster-file').click=()=>{};p.run('startRosterFiles()');
 for(let i=0;i<3;i++) {
   const bytes=new TextEncoder().encode(parts[i]);p.get('canvas-roster-file').files=[{name:'Resource'+i+'.json',size:bytes.length,arrayBuffer:async()=>bytes.buffer}];
   await p.run('readRosterPart()');
 }
 const packed=p.run('pendingAttachment'),joined=JSON.parse(packed.chunks.join(''));
 const stagedCalls=p.calls.map(x=>x.cmd);
 p.handlers['canvas-roster-prepare']=()=>({status:'attachment-prepared',id:f.roster.id,filename:'Supplied-roster.json',kind:'canvas-roster'});
 p.handlers[undefined]=()=>({...f.roster,filename:'Supplied-roster.json'});
 await p.run('confirmAttachment()');const committed=p.run('({kind:activeAttachment.kind,choice:courseFlow.choice_id,pending:pendingAttachment})');
 const acknowledged=p.calls.at(-1);
 await p.run('clearChat()');
 const cancel=await boot();cancel.run(fs.readFileSync(process.argv[1].replace(/app.js$/,'selected-text.js'),'utf8'));
 cancel.run('courseFlow='+JSON.stringify({choice_id:f.choice.choice_id}));cancel.get('canvas-roster-file').click=()=>{};cancel.run('startRosterFiles()');
 const h=deferred(),bytes=new TextEncoder().encode(parts[0]);cancel.get('canvas-roster-file').files=[{name:'Held.json',size:bytes.length,arrayBuffer:()=>h.promise}];
 const work=cancel.run('readRosterPart()');await flush();await cancel.run('clearChat()');h.resolve(bytes.buffer);await work;
 const large=await boot();large.run(fs.readFileSync(process.argv[1].replace(/app.js$/,'selected-text.js'),'utf8'));
 large.run('courseFlow='+JSON.stringify({choice_id:f.choice.choice_id}));large.get('canvas-roster-file').click=()=>{};large.run('startRosterFiles()');
 for(let i=0;i<3;i++){const b=new TextEncoder().encode(' '.repeat(6000)+parts[i]);large.get('canvas-roster-file').files=[{name:'Large.json',size:b.length,arrayBuffer:async()=>b.buffer}];await large.run('readRosterPart()');}
 process.stdout.write(JSON.stringify({joined,kind:packed.kind,stagedCalls,committed,acknowledged,cleared:p.run('[courseFlow,rosterStaging,pendingAttachment]'),late:cancel.run('[courseFlow,rosterStaging,pendingAttachment]'),large:large.run('pendingAttachment'),largeText:large.get('chat-transcript').textContent}));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
'''

CONTACT_RACES=_DRIVER.split('(async()=>{')[0]+r'''
(async()=>{
 const f=JSON.parse(process.argv[2]);
 function setup(p){p.run('activeAttachment='+JSON.stringify(f.roster)+';courseFlow='+JSON.stringify({choice_id:f.choice.choice_id,source:f.choice.source,row:f.choice.course,selected:f.course}));p.handlers['canvas-instructors-preview']=()=>f.instructors;}
 const bad=await boot();setup(bad);const invalid=JSON.parse(JSON.stringify(f.contacts));
 invalid.candidates[0].address_claim=invalid.candidates[0].quote='FORGED@example.test';invalid.candidates[0].citation.wrapper_sha256='0'.repeat(64);
 bad.handlers['contact-preview']=()=>invalid;bad.get('chat-text').value='show instructors';await bad.run('sendChat({preventDefault(){}})');
 const late=await boot();setup(late);late.handlers['contact-preview']=()=>f.contacts;
 late.get('chat-text').value='show instructors';await late.run('sendChat({preventDefault(){}})');
 function all(e){return [e,...e.children.flatMap(all)];}
 const b=all(late.get('chat-transcript')).find(e=>e.listeners.click && e.textContent.startsWith('teacher@example.test'));
 const h=deferred();late.handlers['contact-bind']=()=>h.promise;const work=b.listeners.click();await flush();await late.run('clearChat()');h.resolve(f.bound);await work;
 process.stdout.write(JSON.stringify({bad:bad.get('chat-transcript').textContent,late:late.get('chat-transcript').textContent,binding:late.run('contactBinding'),busy:late.run('chatBusy')}));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
'''

REFUSALS=_DRIVER.split('(async()=>{')[0]+r'''
(async()=>{
 const f=JSON.parse(process.argv[2]),result=[];
 for(const [kind,reason] of [['canvas-roster','canvas-roster-string'],['canvas-courses','canvas-courses-resource-shape'],['canvas-roster','unexpected-failure']]) {
  const p=await boot();p.run('pendingAttachment='+JSON.stringify({basename:'Synthetic.json',chunks:['{}'],kind}));
  p.handlers[kind+'-prepare']=()=>({status:'attachment-prepared',id:f.roster.id,filename:'Synthetic.json',kind});
  p.handlers[undefined]=()=>({status:'rejected',reason});await p.run('confirmAttachment()');
  result.push({reason,status:p.get('attachment-status').textContent,active:p.run('activeAttachment'),calls:p.calls.map(x=>x.cmd)});
 }
 process.stdout.write(JSON.stringify(result));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
'''

class CanvasCourseChatUITests(unittest.TestCase):
    def packets(self,role=None):
        with tempfile.TemporaryDirectory() as root:
            s=UploadSession(Broker(root),Mock())
            try:
                def admit(kind,raw):
                    p=s.prepare('Synthetic.json',kind);return s.admit(p['id'],p['filename'],chunks(raw),True,True,kind)
                course=admit('canvas-courses',b'[{"id":72,"name":"Accounting"},{"id":71,"name":"Accounting"}]')
                preview=s.course_preview(course['id']);choice=s.course_choose(course['id'],preview['review_id'],1,True)
                parts=resources()
                if role is not None:
                    rows=json.loads(parts[1]);rows[0]['role']=role;parts[1]=json.dumps(rows)
                roster=admit('canvas-roster',wrapper(parts));instructors=s.instructor_preview(roster['id'],choice['choice_id'])
                contacts=s.contact_preview(roster['id'],'canvas-roster');bound=s.contact_bind(roster['id'],'canvas-roster',contacts['review_id'],0,True,True)
                draft=s.local_draft(roster['id'],'canvas-roster',bound['binding_id'],'My own words about Wednesday.')
                return dict(course=course,preview=preview,choice=choice,roster=roster,instructors=instructors,contacts=contacts,bound=bound,draft=draft)
            finally:s.close()
    def test_custom_grader_role_is_visible_with_section_and_not_inferred_professor(self):
        path=Path(__file__).resolve().parents[1]/'ui/app.js'
        r=subprocess.run(['node','-e',SCRIPT,str(path),json.dumps(self.packets(role='Grader'))],capture_output=True,text=True,timeout=10)
        self.assertEqual(r.returncode,0,r.stderr);out=json.loads(r.stdout)
        self.assertIn('claimed role Grader · enrollment 1 · section unspecified',out['text'])
        self.assertIn('Instructor identity, section, date applicability and deliverability unverified',out['text'])
    def test_required_field_and_list_ceiling_refusals_give_guidance_but_unknown_commit_stays_unknown(self):
        path=Path(__file__).resolve().parents[1]/'ui/app.js'
        r=subprocess.run(['node','-e',REFUSALS,str(path),json.dumps(self.packets())],capture_output=True,text=True,timeout=10)
        self.assertEqual(r.returncode,0,r.stderr);out=json.loads(r.stdout)
        self.assertIn('required course/user fields, including names',out[0]['status'])
        self.assertIn('at most 128 courses',out[1]['status']);self.assertIn('specific supplied page',out[1]['status'])
        self.assertIn('may already have committed',out[2]['status']);self.assertNotIn('No source was stored',out[2]['status'])
        self.assertTrue(all(row['active'] is None for row in out))

    def test_forged_typed_contact_and_late_binding_after_clear_never_publish(self):
        path=Path(__file__).resolve().parents[1]/'ui/app.js'
        r=subprocess.run(['node','-e',CONTACT_RACES,str(path),json.dumps(self.packets())],capture_output=True,text=True,timeout=10)
        self.assertEqual(r.returncode,0,r.stderr);out=json.loads(r.stdout)
        self.assertNotIn('FORGED',out['bad']);self.assertNotIn('teacher@example.test',out['bad'])
        self.assertNotIn('Selected teacher',out['late']);self.assertIsNone(out['binding']);self.assertFalse(out['busy'])

    def test_three_explicit_file_selections_preserve_raw_strings_and_cancel_or_cap_stores_nothing(self):
        from tests.test_canvas_course_uploads import resources
        path=Path(__file__).resolve().parents[1]/'ui/app.js'
        r=subprocess.run(['node','-e',STAGING,str(path),json.dumps(self.packets()),json.dumps(resources())],capture_output=True,text=True,timeout=10)
        self.assertEqual(r.returncode,0,r.stderr);out=json.loads(r.stdout)
        self.assertEqual(out['kind'],'canvas-roster')
        self.assertEqual([out['joined'][k] for k in ['course_json','enrollments_json','users_json']],resources())
        self.assertEqual(out['stagedCalls'],['model-status']);self.assertEqual(out['committed']['kind'],'canvas-roster');self.assertIsNone(out['committed']['pending']);self.assertTrue(out['acknowledged']['acknowledged']);self.assertTrue(out['acknowledged']['human_selected']);self.assertEqual(out['cleared'],[None,None,None]);self.assertEqual(out['late'],[None,None,None])
        self.assertIsNone(out['large']);self.assertIn('No partial resource was stored',out['largeText'])

    def test_course_choice_typed_contact_literal_draft_and_clear_refuses_late_or_invalid_packets(self):
        path=Path(__file__).resolve().parents[1]/'ui/app.js'
        r=subprocess.run(['node','-e',SCRIPT,str(path),json.dumps(self.packets())],capture_output=True,text=True,timeout=10)
        self.assertEqual(r.returncode,0,r.stderr);out=json.loads(r.stdout)
        self.assertIn('My own words about Wednesday.',out['text']);self.assertIn('LOCAL USER-WRITTEN DRAFT',out['text'])
        self.assertIn('date applicability',out['text']);self.assertIn('ID 71',out['text'])
        self.assertEqual([x['cmd'] for x in out['calls']],['model-status','canvas-courses-preview','canvas-course-choose','canvas-instructors-preview','contact-preview','contact-bind','local-draft'])
        self.assertNotIn('Accounting',out['late']);self.assertNotIn('PRIVATE_INVALID',out['bad']);self.assertEqual(out['cleared'],[None,None])
        self.assertEqual(out['binding']['kind'],'canvas-roster')

if __name__=='__main__':unittest.main()
