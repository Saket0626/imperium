"""Execute the actual chat entry point with a synthetic native reply."""
import json
import os
from pathlib import Path
import subprocess
import unittest

from tests.test_chat_start import _DRIVER

DRIVER = _DRIVER.split('(async()=>{')[0] + r'''
(async()=>{
 const result={profile:"canvas-tutoring-text-v1",origin:"https://school.example.test",
   course_id:"82",assignment_id:"11",resource_sha256:"a".repeat(64),locator:"/description",
   text:"Show reasoning <without markup>.",omitted_link_destinations:1};
 const p=await boot(), absent=await boot(), late=await boot(), bad=await boot(), login=await boot(), explain=await boot();
 const requests=[];
 for(const instance of [p,late,bad,login,explain])instance.run('window.webkit={messageHandlers:{canvasAssignment:{}}}');
 const connect=(instance,fn)=>{instance.run('window.webkit.messageHandlers.canvasAssignment').postMessage=fn;};
 connect(p,async r=>{requests.push(r);return result;});
 connect(bad,async()=>({...result,assignment_id:"12",text:"WRONG_ASSIGNMENT"}));
 const held=deferred(), cancellations=[];
 connect(late,r=>r.cancel?(cancellations.push(r),Promise.resolve(null)):held.promise);
 const send=instance=>{instance.get('chat-text').value='Read Canvas assignment 11 in course 82';return instance.run('sendChat({preventDefault(){}})');};
 await send(p);await send(absent);await send(bad);
 const connectCalls=[];
 connect(login,async r=>{connectCalls.push(r);return {profile:"canvas-connection-message-v1",message:"Canvas status from native."};});
 login.get('chat-text').value='Connect Canvas';await login.run('sendChat({preventDefault(){}})');
 const gmailCalls=[];
 connect(login,async r=>{gmailCalls.push(r);return {profile:"canvas-connection-message-v1",message:"Gmail account status."};});
 login.get('chat-text').value='Connect Gmail';await login.run('sendChat({preventDefault(){}})');
 const explanationRequests=[];
 connect(explain,async r=>{explanationRequests.push(r);return {...result,explanation:{answer:"Explain the reasoning.",evidence_ids:["u0"],limit_ids:[]}};});
 explain.get('chat-text').value='Explain Canvas assignment 11 in course 82';await explain.run('sendChat({preventDefault(){}})');
 const discovery=await boot({messageHandlers:{canvasAssignment:{}}},"canvas"), discoveryCalls=[];
 if(process.env.TEST_CALENDAR)discovery.run('const DraftClock=Date; Date=class extends DraftClock {constructor(...a){super(...(a.length?a:["2030-02-05T16:00:00Z"]));}};');
 connect(discovery,async r=>{
   discoveryCalls.push(r);
   if(r.course_clue)return {profile:"canvas-discover-courses-v1",course_clue:r.course_clue,
     origin:result.origin,coverage_complete:false,matches:[{course_id:"82",code:"ACCT 2301",name:"Accounting"}]};
   if(r.calendar_day) return {profile:"canvas-course-calendar-candidates-v1",origin:result.origin,
     course_id:"82",day:r.calendar_day,course_time_zone:"America/Chicago",section_id:"3",coverage_complete:false,omitted_count:0,resource_sha256:"a".repeat(64),
     candidates:[{locator:"/0",title:"Course meeting",start_at:r.calendar_day+"T10:00:00Z",
                  end_at:r.calendar_day+"T11:00:00Z",event_id:"10"}]};
   if(r.draft_outcome_only && process.env.TEST_GMAIL_RECHECK)
     return {profile:"canvas-gmail-send-result-v1",status:process.env.TEST_GMAIL_RECHECK==="new-send"
       ? "gmail-accepted" : "gmail-already-accepted",receipt:"synthetic-id"};
   if(r.draft_ticket && process.env.TEST_GMAIL_RESULT) {
     const invalid = process.env.TEST_GMAIL_RESULT === "invalid-receipt";
     const status = invalid ? "gmail-accepted" : process.env.TEST_GMAIL_RESULT;
     const receipt = ["gmail-accepted","gmail-already-accepted"].includes(status) ? {receipt:invalid ? "unsafe receipt" : "synthetic-id"} : {};
     return {profile:"canvas-gmail-send-result-v1",status,...receipt};
   }
   if(r.draft_ticket)return {profile:"canvas-local-professor-draft-v1",to:"a@example.test",course_id:"82",
     subject:r.message_subject,body:r.message_body};
   return {profile:"canvas-discover-syllabus-v1",course_id:r.syllabus_course_id,origin:result.origin,draft_ticket:"d".repeat(32),
     contacts:process.env.TEST_MISSING_SYLLABUS ? [] : [{address:"a@example.test",line:1,excerpt:"Professor: a@example.test"}],
     syllabus_unavailable:process.env.TEST_MISSING_SYLLABUS ? true : undefined,
     resource_sha256:"a".repeat(64),omitted_contacts:0,
     course_time_zone:"America/Chicago",student_sections:["3"],teachers:[{name:"Instructor",section_id:"3",
       address:process.env.TEST_GMAIL_RECHECK==="wrong-recipient"&&discoveryCalls.length>3 ? "other@example.test" : "a@example.test"}]};
 });
 discovery.get('chat-text').value=process.env.TEST_PROFESSOR_PROMPT || 'Email my ACCT professor';await discovery.run('sendChat({preventDefault(){}})');
 const walk=node=>[node,...node.children.flatMap(walk)];
 const pick=walk(discovery.get('chat-transcript')).find(n=>n.listeners.click && n.textContent==='ACCT 2301 · Accounting');
 await pick.listeners.click();
 const transcript=discovery.get('chat-transcript');
 const teacher=walk(transcript).find(n=>n.listeners.click && n.textContent.startsWith('Draft to Instructor'));
 teacher.listeners.click();
 const subject=walk(transcript).find(n=>n.placeholder==='Subject');
 const review=walk(transcript).find(n=>n.listeners.click && n.textContent==='Review local draft');
 const body=review.parent.children.at(-2);
 const beforeDraft={subject:subject.value,body:body.value,requests:discoveryCalls.length};
 if(process.env.TEST_CALENDAR){
  const command=async text=>{discovery.get("chat-text").value=text;await discovery.run("sendChat({preventDefault(){}})");};
  if(process.env.TEST_CALENDAR.startsWith("typed")){
   await command("Use reviewed professor course date");
   await command("Check professor course date 2030-02-06");
  }else{
   walk(transcript).find(n=>n.type==="date").value="2030-02-06";
   await walk(transcript).find(n=>n.textContent==="Check course calendar" && n.listeners.click).listeners.click();
  }
  beforeDraft.afterCalendar=body.value;
  const use=walk(transcript).find(n=>n.listeners.click && n.textContent.startsWith("Use Wednesday, February 6, 2030"));
  beforeDraft.canUseDate=Boolean(use && !use.hidden);
  if(process.env.TEST_CALENDAR.startsWith("typed")){
   if(process.env.TEST_CALENDAR==="typed-invalid")await command("Check professor course date 2030-02-31");
   await command("Use reviewed professor course date");
   beforeDraft.afterDateChoice=body.value;
  }else if(process.env.TEST_CALENDAR === "use" || process.env.TEST_CALENDAR === "stale"){
   if(!beforeDraft.canUseDate) throw new Error("Date candidate was hidden");
   if(process.env.TEST_CALENDAR === "stale") body.value += " Thanks.";
   use.listeners.click();
   beforeDraft.afterDateChoice=body.value;
  }
 }
 if(!process.env.TEST_PROFESSOR_PROMPT){
  subject.value='Homework 6';
  body.value='Could I ask about the deadline?';
 }
 await review.listeners.click();
 if(process.env.TEST_GMAIL_RECHECK){
   const command=async text=>{discovery.get("chat-text").value=text;await discovery.run("sendChat({preventDefault(){}})");};
   const active=label=>walk(transcript).find(n=>!n.disabled&&n.listeners.click&&n.textContent.startsWith(label));
   const recovery=active("Recheck saved Gmail outcome");
   if(!recovery)throw Error("Missing read-only recovery");
   if(process.env.TEST_GMAIL_RECHECK==="clear"){
     await discovery.run("clearChat()");
     await recovery.listeners.click();
     await command("Recheck saved Gmail outcome");
     if(discoveryCalls.slice(3).some(r=>!r.cancel))throw Error("Cleared outcome recovery dispatched");
   }else{
     await command("Recover unsent professor wording");
     if(discoveryCalls.length!==3)throw Error("Uncertain send entered generic recovery");
     await command("Recheck saved Gmail outcome");
     await command("Course: ACCT");
     await active("ACCT 2301 · Accounting").listeners.click();
     if(process.env.TEST_GMAIL_RECHECK==="wrong-recipient"){
       if(active("Check outcome for Instructor")||!active("Try another course"))throw Error("Changed recipient was offered");
     }else{
       await active("Check outcome for Instructor").listeners.click();
       const check=active("Review saved Gmail outcome");
       const [nextSubject,nextBody]=check.parent.children.slice(-3,-1);
       if(!nextSubject.readOnly || !nextBody.readOnly)throw Error("Outcome wording is editable");
       await command("Professor draft body: Changed wording");
       if(discoveryCalls.length!==5)throw Error("Outcome was dispatched without review");
       const exactBody=nextBody.value;
       nextBody.value="Unexpected edit";
       await check.listeners.click();
       if(discoveryCalls.length!==5)throw Error("Changed wording reached native");
       nextBody.value=exactBody;
       await check.listeners.click();
       await check.listeners.click();
     }
   }
 }


 const pending=send(late);await flush();await late.run('clearChat()');held.resolve(result);await pending;
 process.stdout.write(JSON.stringify({discoveryCalls,beforeDraft,discovery:discovery.get('chat-transcript').textContent,requests,cancellations,text:p.get('chat-transcript').textContent,
   absent:absent.get('chat-transcript').textContent,bad:bad.get('chat-transcript').textContent,
   late:late.get('chat-transcript').textContent,commands:p.calls.map(c=>c.cmd),connectCalls,gmailCalls,login:login.get("chat-transcript").textContent,loginCommands:login.calls.map(c=>c.cmd),explanationRequests,explanation:explain.get("chat-transcript").textContent}));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
'''


PDF_DRAFT_DRIVER = (_DRIVER.split('(async()=>{')[0]
    .replace(' setAttribute(){}', ' focus(){} setAttribute(){}')
    .replace('const b=JSON.parse(o.body);',
             "const b=url==='/api/asr-file'?{cmd:'audio-binary'}:JSON.parse(o.body);")
    .replace('return {json:async()=>result};', 'return {ok:true,json:async()=>result};'))+r'''
const origin="https://school.example.test", address="teacher@example.test";
const prompt="Email my ACCT professor that I cannot make it next Wednesday.";
const subject="Class message", body="I cannot make it next Wednesday.";
const walk=node=>[node,...node.children.flatMap(walk)];
async function exercise(mode) {
 const requests=[], held=deferred(), draft="d".repeat(32), file="b".repeat(32);
 const source={file_id:"91",metadata_sha256:"a".repeat(64),content_sha256:"b".repeat(64),
               section_id:"3",page:2,line:7};
 const bridge={messageHandlers:{canvasAssignment:{postMessage:async r=>{
  requests.push(r);
  if(r.course_clue)return {profile:"canvas-discover-courses-v1",origin,course_clue:"ACCT",coverage_complete:false,
    matches:[{course_id:"82",code:"ACCT 2301",name:"Accounting"}]};
  if(r.syllabus_course_id)return {profile:"canvas-discover-syllabus-v1",origin,course_id:"82",contacts:[],
    resource_sha256:"c".repeat(64),file_references:["91"],file_ticket:file,pdf_review_available:true,draft_ticket:draft,
    course_time_zone:"America/Chicago",student_sections:["3"],teachers:[{name:"Instructor",section_id:"3",address}]};
  if(r.file_ticket) {
   if(mode==="retired")await held.promise;
   return {profile:"canvas-pdf-contact-candidates-v1",origin,course_id:"82",file_id:source.file_id,
     metadata_sha256:source.metadata_sha256,content_sha256:source.content_sha256,omitted_contacts:0,
     has_text_gaps:mode==="coverage-type"?"false":false,
     ...(mode==="digest-array"?{content_sha256:[source.content_sha256]}:{}),
     contacts:[{address,page:2,line:7},{address:mode==="invalid-address"?"Malformed PDF address canary":"unmatched@example.test",page:3,line:8}],
     recipient_verified:false,roster_matches:[{teacher_index:0,address,section_id:mode==="foreign-section"?"4":"3",page:2,line:7}]};
  }
  if(r.calendar_day)return {profile:"canvas-course-calendar-candidates-v1",origin,course_id:"82",day:r.calendar_day,
    course_time_zone:"America/Chicago",section_id:"3",coverage_complete:false,omitted_count:0,resource_sha256:"c".repeat(64),
    candidates:[{locator:"/0",title:"Course meeting",start_at:r.calendar_day+"T10:00:00Z",
      end_at:r.calendar_day+"T11:00:00Z",event_id:"10"}]};
  if(r.draft_ticket)return {profile:"canvas-local-professor-draft-v1",to:address,course_id:"82",
    subject:r.message_subject,body:r.message_body,pdf_support:{...source,
      content_sha256:mode==="wrong-digest"?"e".repeat(64):source.content_sha256}};
  return null;
 }}}};
 const p=await boot(bridge,"canvas"), transcript=p.get("chat-transcript");
 const click=(name)=>walk(transcript).find(n=>n.listeners.click && n.textContent===name).listeners.click();
 let beforeSend;
 if(mode==="transcript"){
  const id="00000000-0000-4000-8000-000000000027";
  p.get("asr-file").files=[{name:"synthetic.wav",size:100,arrayBuffer:async()=>new Uint8Array(100).buffer}];
  p.handlers["asr-prepare"]=()=>({status:"asr-prepared",id,epoch:7});
  p.handlers["audio-binary"]=()=>({status:"asr-transcript",id,epoch:7,text:prompt});
  p.run("chooseASR()");await p.run("confirmASR()");
  beforeSend={requests:requests.length,text:p.get("chat-text").value,chat:transcript.textContent};
  }else p.get("chat-text").value=mode.startsWith("course-question")?"Email my professor that "+body:
   mode.startsWith("followup")?"Email my ACCT professor":prompt;
 await p.run("sendChat({preventDefault(){}})");
 let beforeCourse;
 if(mode.startsWith("course-question")){
  beforeCourse={count:requests.length,clarification:transcript.textContent};
  if(mode==="course-question-clear")await p.run("clearChat()");
  p.get("chat-text").value="Course: ACCT";await p.run("sendChat({preventDefault(){}})");
  if(mode==="course-question-clear")return {requests,text:transcript.textContent,beforeCourse};
 }
 await click("ACCT 2301 · Accounting");
 if(mode!=="unreviewed" && mode!=="calendar-first" && !mode.startsWith("followup")){
  const reading=click("Review file 91");await flush();
  if(mode==="retired")await p.run("clearChat()");
  held.resolve();await reading;
 }
 if(mode==="retired")return {requests,text:transcript.textContent};
 const beforeChoice=requests.length;
 const choices=walk(transcript).filter(n=>n.listeners.click && n.textContent.startsWith("Draft to ")).map(n=>n.textContent);
 await click("Draft to Instructor <teacher@example.test> · Section 3");
 if(mode.startsWith("followup")){
  if(mode==="followup-clear")await p.run("clearChat()");
  if(mode==="followup-other"){
   p.get("chat-text").value="Connect Gmail";await p.run("sendChat({preventDefault(){}})");
  }
  p.get("chat-text").value="Tell them: "+body;await p.run("sendChat({preventDefault(){}})");
  if(mode!=="followup"){
   const stale=walk(transcript).find(n=>n.textContent==="Review local draft" && n.listeners.click);
   if(stale)await stale.listeners.click();
   return {requests,text:transcript.textContent,staleDisabled:stale?.disabled};
  }
  p.get("chat-text").value="Tell them: overwrite";await p.run("sendChat({preventDefault(){}})");
 }
 if(mode==="transcript" || mode==="calendar-first"){
  walk(transcript).find(n=>n.type==="date").value="2030-02-06";
  await click("Check course calendar");
 }
 if(mode==="calendar-first")await click("Review file 91");
 const beforeReview=requests.length;
 await click("Review local draft");
 return {requests,text:transcript.textContent,choices,beforeSend,beforeChoice,beforeReview,beforeCourse};
}
(async()=>{
 const result={};
 for(const mode of ["typed","transcript","calendar-first","foreign-section","wrong-digest","digest-array","invalid-address","coverage-type","unreviewed","retired",
                     "followup","followup-clear","followup-other","course-question","course-question-clear"])
  result[mode]=await exercise(mode);
 process.stdout.write(JSON.stringify(result));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
'''


class CanvasTutoringChatTests(unittest.TestCase):

    def test_explicit_assignment_metadata_preview_preserves_source_uncertainty(self):
        path = Path(__file__).resolve().parents[1] / 'ui/app.js'
        driver = _DRIVER.split('(async()=>{')[0] + r"""
(async()=>{
 const results={};
 for(const mode of ["value","null","missing","wrong-mode","unexpected","bad-state"]){
   const native=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage:r=>{
     native.push(r);
     const claims={title:"Synthetic title",due_state:mode,due_at:null};
     if(mode==="value")claims.due_at="2030-12-03T14:30:00-00:00";
     if(mode==="unexpected")claims.due_state="null";
     const result={profile:"canvas-tutoring-text-v1",origin:"https://school.example.test",
       course_id:"82",assignment_id:"11",resource_sha256:"a".repeat(64),locator:"/description",
       text:"Synthetic body",omitted_link_destinations:0};
     if(mode!=="wrong-mode")result.planning_claims=claims;
     return result;
   }}}},"canvas");
   const baseline=p.calls.length;
   p.get("chat-text").value="Read Canvas assignment 11 in course 82"+(mode==="unexpected"?"":" for planning");
   await p.run("sendChat({preventDefault(){}})");
   results[mode]={native,text:p.get("chat-transcript").textContent,commands:p.calls.slice(baseline).map(c=>c.cmd)};
 }
 process.stdout.write(JSON.stringify(results));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
"""
        ran = subprocess.run(['node', '-e', driver, str(path)], capture_output=True, text=True, timeout=10)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        for mode, row in json.loads(ran.stdout).items():
            with self.subTest(mode=mode):
                request = dict(course_id='82', assignment_id='11')
                if mode != 'unexpected':
                    request['planning_preview'] = True
                self.assertEqual(row['native'], [request])
                self.assertEqual(row['commands'], [])
                if mode in ('wrong-mode', 'unexpected', 'bad-state'):
                    self.assertNotIn('Synthetic title', row['text'])
                    self.assertNotIn('Synthetic body', row['text'])
                    continue
                expected = {'value': 'Canvas reported deadline: 2030-12-03T14:30:00-00:00',
                            'null': 'Canvas reported no deadline.',
                            'missing': 'Canvas did not return a deadline field.'}
                self.assertIn(expected[mode], row['text'])
                self.assertIn('Synthetic title', row['text'])
                self.assertIn('Synthetic body', row['text'])

    def test_connected_assignment_planning_preview_requires_current_native_receipt(self):
        path = Path(__file__).resolve().parents[1]/'ui/app.js'
        driver = _DRIVER.split('(async()=>{')[0] + r"""
(async()=>{
 const outcomes={};
 for(const mode of ["current","changed","declined","retired","expired","no-ticket","setup-before","setup-during","setup-during-read"]){
  const native=[], held=deferred(), token="c".repeat(32);
  const source={origin:"https://school.example.test",course_id:"82",assignment_id:"11",resource_sha256:"a".repeat(64)};
  const bridge={messageHandlers:{canvasAssignment:{postMessage:r=>{
   native.push(r);
   if(r.cancel)return null;
   if(r.assignment_plan_ticket){
    if(["retired","setup-during"].includes(mode))return held.promise;
    if(mode==="declined")return null;
    return {...source,profile:"canvas-assignment-planning-preview-v1",
      resource_sha256:mode==="changed"?"b".repeat(64):source.resource_sha256};
   }
   if(mode==="setup-during-read")return held.promise;
   return {...source,profile:"canvas-tutoring-text-v1",locator:"/description",
     text:"Synthetic instructions",omitted_link_destinations:0,planning_ticket:mode==="no-ticket"?undefined:token};
  }}}};
  const p=await boot(bridge,"canvas"),transcript=p.get("chat-transcript");
  const walk=n=>[n,...n.children.flatMap(walk)];
  p.get("chat-text").value="Read Canvas assignment 11 in course 82";
  const reading=p.run("sendChat({preventDefault(){}})");
  if(mode==="setup-during-read"){
   await flush();
   await p.get("open-account-setup").listeners.click();
   await p.get("skip-account-setup").listeners.click();
   held.resolve({...source,profile:"canvas-tutoring-text-v1",locator:"/description",
     text:"Synthetic instructions",omitted_link_destinations:0,planning_ticket:token});
  }
  await reading;
  const before=native.slice();
  const button=walk(transcript).find(n=>n.listeners.click && n.textContent==="Preview this assignment for planning");
  if(mode==="expired")p.run("Date=class extends Date{static now(){return new this().getTime()+360000;}}");
  const visit=async()=>{
   await p.get("open-account-setup").listeners.click();
   await p.get("skip-account-setup").listeners.click();
  };
  if(mode==="setup-before")await visit();
  if(button){
   const pending=button.listeners.click();
   if(mode==="setup-during"){await flush();await visit();held.resolve({...source,profile:"canvas-assignment-planning-preview-v1"});}
   if(mode==="retired"){await flush();await p.run("clearChat()");held.resolve({...source,profile:"canvas-assignment-planning-preview-v1"});}
   await pending;await button.listeners.click();
  }
  if(mode==="current"){
   for(const due of ["2030-12-03T14:30:00-00:00","2030-12-03T14:30:01Z","next Wednesday"]){
    p.get("chat-text").value="Check assignment work window: 60 minutes by "+due;
    await p.run("sendChat({preventDefault(){}})");
   }
  }
  outcomes[mode]={native,before,button:!!button,text:transcript.textContent,local:p.calls.map(c=>c.cmd)};
 }
 process.stdout.write(JSON.stringify(outcomes));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
"""
        ran=subprocess.run(['node','-e',driver,str(path)],capture_output=True,text=True,timeout=10)
        self.assertEqual(ran.returncode,0,ran.stderr)
        for mode,row in json.loads(ran.stdout).items():
            with self.subTest(mode=mode):
                read=dict(course_id='82',assignment_id='11')
                self.assertEqual(row['before'],[read])
                extra=[] if mode in ('expired','no-ticket','setup-before','setup-during-read') else [dict(assignment_plan_ticket='c'*32)]
                if mode=='retired':
                    extra.append(dict(cancel=True))
                self.assertEqual(row['native'],[read]+extra)
                self.assertEqual(row['button'],mode not in ('no-ticket','setup-during-read'))
                if mode=='setup-during-read':self.assertNotIn('Synthetic instructions',row['text'])
                self.assertEqual('Canvas assignment planning preview' in row['text'],mode=='current')
                self.assertEqual(row['local'],['model-status','chat-clear'] if mode=='retired' else ['model-status'])

    def test_syllabus_pdf_only_corroborates_explicit_roster_draft_in_typed_and_transcribed_chat(self):
        path = Path(__file__).resolve().parents[1]/'ui/app.js'
        ran = subprocess.run(['node','-e',PDF_DRAFT_DRIVER,str(path)],capture_output=True,text=True,timeout=10)
        self.assertEqual(ran.returncode,0,ran.stderr)
        out = json.loads(ran.stdout)
        draft = dict(draft_ticket='d'*32,teacher_index=0,message_subject='Class message',
                     message_body='I cannot make it next Wednesday.')
        discover = [dict(course_clue='ACCT'),dict(syllabus_course_id='82')]
        pdf = dict(file_ticket='b'*32,file_id='91')
        for mode, result in out.items():
            with self.subTest(mode=mode):
                if mode.startswith('course-question'):
                    self.assertEqual(result['beforeCourse']['count'],0)
                    self.assertIn('Which course?',result['beforeCourse']['clarification'])
                    if mode=='course-question-clear':
                        self.assertEqual(result['requests'],[dict(cancel=True)])
                        self.assertIn('Start an email request',result['text'])
                        continue
                self.assertEqual(result['requests'][:2],discover)
                if mode == 'retired':
                    self.assertEqual(result['requests'][2:],[pdf,{'cancel':True}])
                    self.assertNotIn('teacher@example.test',result['text'])
                    continue
                if mode == 'followup-clear':
                    self.assertEqual(result['requests'],discover+[{'cancel':True}])
                    self.assertIn('Choose the Canvas instructor first',result['text'])
                    continue
                if mode == 'followup-other':
                    self.assertEqual(result['requests'],discover+[{'cancel':True},{'gmail_action':'connect'}])
                    self.assertTrue(result['staleDisabled'])
                    self.assertNotIn('Local email draft',result['text'])
                    continue
                self.assertEqual(result['choices'],['Draft to Instructor <teacher@example.test> · Section 3'])
                expected = [] if mode in ('unreviewed','followup','calendar-first') else [pdf]
                if mode == 'followup':
                    self.assertIn('Nothing was sent.',result['text'])
                    self.assertIn('Your current email draft was kept',result['text'])
                self.assertEqual(result['beforeChoice'],2+len(expected))
                if mode == 'transcript':
                    self.assertEqual(result['beforeSend']['requests'],0)
                    self.assertEqual(result['beforeSend']['text'],
                                     'Email my ACCT professor that I cannot make it next Wednesday.')
                    self.assertNotIn('ACCT',result['beforeSend']['chat'])
                    expected.append(dict(draft_ticket='d'*32,calendar_day='2030-02-06',teacher_index=0))
                    self.assertIn('Course meeting',result['text'])
                if mode == 'calendar-first':
                    expected.extend([dict(draft_ticket='d'*32,calendar_day='2030-02-06',teacher_index=0),pdf])
                    self.assertIn('Course meeting',result['text'])
                self.assertEqual(result['beforeReview'],2+len(expected))
                self.assertEqual(result['requests'],discover+expected+[draft])
                self.assertIn('Local email draft',result['text'])
                if mode in ('digest-array','invalid-address','coverage-type'):
                    self.assertNotIn('Syllabus PDF contact candidates', result['text'])
                    self.assertNotIn('Malformed PDF address canary', result['text'])
                citation='Address also appears in syllabus file 91, page 2, line 7'
                badge='Also listed for a Canvas teacher in your returned section 3'
                self.assertEqual(citation in result['text'],mode in ('typed','transcript','calendar-first','course-question'))
                self.assertEqual(badge in result['text'],mode in ('typed','transcript','calendar-first','wrong-digest','course-question'))

    def test_show_numbered_question_uses_only_the_current_canvas_description(self):
        path = Path(__file__).resolve().parents[1]/'ui/app.js'
        driver = _DRIVER.split('(async()=>{')[0] + r'''
(async()=>{
 const requests=[];
 const bridge={messageHandlers:{canvasAssignment:{postMessage:async fields=>{
  requests.push(fields);
  if(fields.cancel||fields.canvas_action)return null;
  const text=fields.assignment_id==="11"?
    "Course instructions\nQuestion 11.1: A different label.\nQuestion 11: Compare these entries.\nGive one reason.\n12. Keep this separate.":
    "11. First possible entry\nQuestion 11: Another possible entry.";
  return {profile:"canvas-tutoring-text-v1",origin:"https://school.example.test",course_id:"82",
   assignment_id:fields.assignment_id,locator:"/description",resource_sha256:"a".repeat(64),
   omitted_link_destinations:0,text};
 }}}};
 const page=await boot(bridge,"canvas"),transcript=page.get("chat-transcript");
 const send=async text=>{page.get("chat-text").value=text;await page.run("sendChat({preventDefault(){}})");};
 const show="Show question 11 from this assignment.";
 await send(show);
 const absent=transcript.textContent;
 await send("Read Canvas assignment 11 in course 82");
 await send(show);
 const excerpts=transcript.children.filter(n=>n.children[0]?.textContent==="Question 11 in Canvas");
 await send("Show question 99 in this assignment");
 const missing=transcript.textContent;
 await send("Read Canvas assignment 12 in course 82");
 await send(show);
 const ambiguous=transcript.textContent;
 await send("Canvas status");
 await send(show);
 const afterStatus=transcript.children.at(-1).textContent;
 await page.run("clearChat()");
 await send(show);
 process.stdout.write(JSON.stringify({absent,missing,ambiguous,afterStatus,cleared:transcript.textContent,requests,
  excerpts:excerpts.map(row=>row.textContent),commands:page.calls.map(call=>call.cmd)}));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
'''
        ran = subprocess.run(['node','-e',driver,str(path)],capture_output=True,text=True,timeout=10)
        self.assertEqual(ran.returncode,0,ran.stderr)
        seen = json.loads(ran.stdout)
        self.assertEqual(len(seen['excerpts']),1)
        self.assertIn('Question 11: Compare these entries.\nGive one reason.',seen['excerpts'][0])
        self.assertIn('Canvas course 82 · Assignment 11 · Extracted description line 3',seen['excerpts'][0])
        self.assertNotIn('Keep this separate',seen['excerpts'][0])
        self.assertIn('couldn’t find that question number',seen['missing'])
        self.assertIn('instructions repeat that question number',seen['ambiguous'])
        for state in ('absent','afterStatus','cleared'):
            self.assertIn('Read a Canvas assignment in this chat first.',seen[state])
        self.assertEqual(seen['requests'],[dict(course_id='82',assignment_id='11'),
                                           dict(course_id='82',assignment_id='12'),dict(canvas_action='status'),dict(cancel=True)])
        self.assertEqual(seen['commands'],['model-status','chat-clear'])

    def test_explain_current_question_checks_source_and_original_citations(self):
        path = Path(__file__).resolve().parents[1]/'ui/app.js'
        driver = _DRIVER.split('(async()=>{')[0] + r'''
(async()=>{
 const outcomes={};
 for(const mode of ["approved","changed","foreign-citation","duplicate","declined","selected-lines","invalid-range"]){
  const requests=[],origin="https://school.example.test",ticket="a".repeat(32),digest="b".repeat(64);
  const source={profile:"canvas-tutoring-text-v1",origin,course_id:"82",assignment_id:"11",locator:"/description",
    text:"Other text\nQuestion 11: Compare the entries.\nGive one reason.\nQuestion 12: Different task.",
    resource_sha256:digest,omitted_link_destinations:0,professor_ticket:ticket};
  if(mode==="duplicate"||mode==="selected-lines")source.text+="\n11) Repeated.";
  const bridge={messageHandlers:{canvasAssignment:{postMessage:async fields=>{
   requests.push(fields);
   if(fields.assignment_id)return source;
   if(mode==="declined")return null;
   return {...source,...(fields.source_lines?{source_lines:[2,3]}:{question_number:"11"}),
    resource_sha256:mode==="changed"?"c".repeat(64):digest,
    explanation:{answer:"Compare both entries.",evidence_ids:[mode==="foreign-citation"?"u3":"u1"],limit_ids:[]}};
  }}}};
  const page=await boot(bridge,"canvas"),transcript=page.get("chat-transcript");
  const say=async text=>{page.get("chat-text").value=text;await page.run("sendChat({preventDefault(){}})");};
  await say("Read Canvas assignment 11 in course 82");
  if(mode==="invalid-range")await say("Explain lines 2 to 8 from this assignment.");
  else await say("Explain question 11 from this assignment.");
  if(mode==="selected-lines"){
   await say("Show assignment lines.");
   await say("Explain lines 2 through 3 from this assignment.");
  }
  outcomes[mode]={requests,text:transcript.textContent,commands:page.calls.map(call=>call.cmd)};
 }
 process.stdout.write(JSON.stringify(outcomes));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
'''
        ran = subprocess.run(['node','-e',driver,str(path)],capture_output=True,text=True,timeout=10)
        self.assertEqual(ran.returncode,0,ran.stderr)
        seen = json.loads(ran.stdout)
        read = dict(course_id='82',assignment_id='11')
        explain = dict(assignment_professor_ticket='a'*32,question_number='11')
        self.assertEqual(seen['duplicate']['requests'],[read])
        self.assertEqual(seen['invalid-range']['requests'],[read])
        self.assertEqual(seen['selected-lines']['requests'],[read,dict(
            assignment_professor_ticket='a'*32,source_lines=[2,3])])
        self.assertIn('Canvas assignment lines',seen['selected-lines']['text'])
        self.assertIn('Local explanation of lines 2 to 3',seen['selected-lines']['text'])
        for name in ('approved','changed','foreign-citation','declined'):
            self.assertEqual(seen[name]['requests'],[read,explain])
            self.assertEqual('Local explanation of question 11' in seen[name]['text'],name=='approved')
            self.assertEqual(seen[name]['commands'],['model-status'])
        self.assertIn('Extracted description line 2',seen['approved']['text'])
        self.assertIn('No question explanation was returned.',seen['changed']['text'])
        self.assertIn('did not return a supported explanation',seen['foreign-citation']['text'])

    def test_inflight_assignment_read_retires_after_canvas_access_loss(self):
        path = Path(__file__).resolve().parents[1] / 'ui/app.js'
        prefix = _DRIVER.split('(async()=>{')[0].replace(
            'window:{addEventListener(){},dispatchEvent(){}}',
            'window:{events:new Map(),addEventListener(k,fn){this.events.set(k,fn);},dispatchEvent(e){this.events.get(e.type)?.(e);}}',
        )
        scenario = r"""
        (async()=>{
         const rows=[];
         for(const initial of [true,false]){
          const held=deferred(), requests=[];
          const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
            requests.push(q); return held.promise;
          }}}},'canvas');
          p.get('chat-text').value='Read Canvas assignment 11 in course 82';
          const pending=p.run('sendChat({preventDefault(){}})');
          while(!requests.length)await Promise.resolve();
          p.run("window.dispatchEvent({type:'imperium-canvas-connection-changed',detail:{initial:"+initial+"}})");
          held.resolve({profile:'canvas-tutoring-text-v1',origin:'https://school.example.test',
            course_id:'82',assignment_id:'11',resource_sha256:'a'.repeat(64),locator:'/description',
            text:'Synthetic expired assignment',omitted_link_destinations:0});
          await pending;
          rows.push({initial,requests,text:p.get('chat-transcript').textContent,busy:p.run('chatBusy')});
         }
         process.stdout.write(JSON.stringify(rows));
        })().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1});
        """
        ran = subprocess.run(['node', '-e', prefix + scenario, str(path)], capture_output=True, text=True, timeout=8)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        rows = json.loads(ran.stdout)
        self.assertEqual([row['initial'] for row in rows], [True, False])
        for row in rows:
            with self.subTest(initial=row['initial']):
                self.assertEqual(row['requests'], [dict(course_id='82', assignment_id='11')])
                self.assertFalse(row['busy'])
                self.assertEqual('Synthetic expired assignment' in row['text'], row['initial'])

    def test_assignment_navigation_and_question_controls_retire_after_setup(self):
        path = Path(__file__).resolve().parents[1]/'ui/app.js'
        driver = _DRIVER.split('(async()=>{')[0] + r"""
(async()=>{
 const native=[], token="c".repeat(32);
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage:q=>{
  native.push(q);
  if(q.assignment_id)return {profile:"canvas-tutoring-text-v1",origin:"https://school.example.test",
   course_id:"82",assignment_id:"11",resource_sha256:"a".repeat(64),locator:"/description",
   text:"Question 11: Synthetic instruction", omitted_link_destinations:0,
   professor_ticket:token, assignment_navigation_ticket:token,
   ...(q.planning_preview?{planning_claims:{title:"Assignment",due_state:"value",due_at:"2030-12-04T12:00:00Z"}}:{})};
  return null;
 }}}},"canvas");
 const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
 await say("Read Canvas assignment 11 in course 82");
 const t=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
 const button=label=>walk(t).find(n=>n.listeners.click && n.textContent===label);
 await p.get("open-account-setup").listeners.click();
 await p.get("skip-account-setup").listeners.click();
 await button("Open this Canvas assignment in Chrome").listeners.click();
 await button("Show numbered assignment lines").listeners.click();
 await say("Explain question 11 from this assignment.");
 p.run('Date.now=()=>Date.parse("2030-12-02T18:00:00Z")');
 await say("Read Canvas assignment 11 in course 82 for planning");
 const form=walk(t).find(n=>n.listeners.submit && n.textContent.includes("Preview assignment reminder"));
 const day=walk(form).find(n=>n.type==="date");day.value="2030-12-03";
 await p.get("open-account-setup").listeners.click();
 await p.get("skip-account-setup").listeners.click();
 await form.listeners.submit({preventDefault(){}});
 process.stdout.write(JSON.stringify({native,text:t.textContent}));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
"""
        ran = subprocess.run(['node','-e',driver,str(path)],capture_output=True,text=True,timeout=10)
        self.assertEqual(ran.returncode,0,ran.stderr)
        row = json.loads(ran.stdout)
        self.assertEqual(row['native'],[dict(course_id='82',assignment_id='11'),
                                        dict(course_id='82',assignment_id='11',planning_preview=True)])
        self.assertNotIn("Canvas assignment lines",row['text'])
        self.assertIn("Review the assignment deadline again",row['text'])
        self.assertNotIn("Proposed reminder for Assignment",row['text'])

    def test_current_tutoring_result_can_start_a_local_instructor_draft(self):
        path = Path(__file__).resolve().parents[1]/'ui/app.js'
        prefix = _DRIVER.split('(async()=>{')[0].replace(
            'window:{addEventListener(){},dispatchEvent(){}}',
            'window:{events:new Map(),addEventListener(k,fn){this.events.set(k,fn);},dispatchEvent(e){this.events.get(e.type)?.(e);}}',
        )
        driver = prefix + r'''
(async()=>{
 const outcomes={};
 for(const mode of ["button","typed","typed-email","no-answer","instructions","foreign","cleared","setup-before","setup-during","canvas-before","canvas-during"]){
  const held=deferred(), requests=[],origin="https://school.example.test",ticket="a".repeat(32),draft="d".repeat(32);
  const bridge={messageHandlers:{canvasAssignment:{postMessage:async fields=>{
   requests.push(fields);
   if(fields.assignment_id)return {profile:"canvas-tutoring-text-v1",origin,course_id:"82",assignment_id:"11",
     locator:"/description",resource_sha256:"e".repeat(64),text:"Private assignment instructions",
     omitted_link_destinations:0,professor_ticket:ticket,
     ...(fields.explain?{explanation:{answer:mode==="no-answer"?null:"Private explanation",
      evidence_ids:mode==="no-answer"?[]:["u0"],limit_ids:[]}}:{})};
   if(fields.assignment_professor_ticket && ["setup-during","canvas-during"].includes(mode))return held.promise;
   if(fields.assignment_professor_ticket)return {profile:"canvas-discover-syllabus-v1",origin,
     course_id:mode==="foreign"?"83":"82",contacts:[],resource_sha256:"e".repeat(64),draft_ticket:draft,
     teachers:[{name:"Instructor",section_id:"3",address:"teacher@example.test"}],student_sections:["3"]};
   if(fields.draft_ticket)return {profile:"canvas-local-professor-draft-v1",to:"teacher@example.test",
     course_id:"82",subject:fields.message_subject,body:fields.message_body};
   return null;
  }}}};
  const page=await boot(bridge,"canvas"), transcript=page.get("chat-transcript");
  const walk=node=>[node,...node.children.flatMap(walk)];
  const find=prefix=>walk(transcript).find(n=>n.listeners.click&&n.textContent.startsWith(prefix));
  const send=async text=>{page.get("chat-text").value=text;await page.run("sendChat({preventDefault(){}})");};
  await send((mode==="instructions"?"Read":"Explain")+" Canvas assignment 11 in course 82");
  const choice=find("Draft a question to this assignment");
  const before=requests.slice();
  if(mode==="cleared")await page.run("clearChat()");
  const visit=async()=>{
   await page.get("open-account-setup").listeners.click();
   await page.get("skip-account-setup").listeners.click();
  };
  if(mode==="setup-before")await visit();
  const loseAccess=()=>page.run("window.dispatchEvent({type:'imperium-canvas-connection-changed',detail:{initial:false}})");
  if(mode==="canvas-before")loseAccess();
  if(["setup-during","canvas-during"].includes(mode)){
   const pending=choice.listeners.click();
   await flush();
   if(mode==="setup-during")await visit();else loseAccess();
   held.resolve({profile:"canvas-discover-syllabus-v1",origin,course_id:"82",contacts:[],draft_ticket:draft,
     teachers:[{name:"Old instructor",section_id:"3",address:"old@example.test"}],student_sections:["3"]});
   await pending;
  }else if(mode==="typed")await send("Draft a question to this assignment's instructor.");
  else if(mode==="typed-email")await send("Email this assignment's instructor about question 4.");
  else await choice.listeners.click();
  if(["button","typed","typed-email","no-answer","instructions"].includes(mode)){
   await send("Choose Canvas instructor one.");
   await send("Review my professor draft.");
   await send("Tell them: How do I start the last part?");
   await send("Review my professor draft.");
   await choice.listeners.click();
  }
  outcomes[mode]={before,requests,text:transcript.textContent};
 }
 process.stdout.write(JSON.stringify(outcomes));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
'''
        ran = subprocess.run(['node','-e',driver,str(path)],capture_output=True,text=True,timeout=10)
        self.assertEqual(ran.returncode,0,ran.stderr)
        out = json.loads(ran.stdout)
        read = dict(course_id='82',assignment_id='11',explain=True)
        review = dict(assignment_professor_ticket='a'*32)
        draft = dict(draft_ticket='d'*32,teacher_index=0,draft_local_only=True,
                     message_subject='Question about Canvas assignment 11',
                     message_body='How do I start the last part?')
        instructions = dict(course_id='82',assignment_id='11')
        for name, mode in out.items():
            self.assertEqual(mode['before'],[instructions if name=='instructions' else read])
        for mode in ('button','typed','no-answer','instructions'):
            self.assertEqual(out[mode]['requests'],[instructions if mode=='instructions' else read,review,draft])
            self.assertIn('Local email draft',out[mode]['text'])
        self.assertIn('Local AI did not return a supported explanation.',out['no-answer']['text'])
        draft.pop('draft_local_only')
        self.assertEqual(out['typed-email']['requests'],[read,review,dict(
            draft,message_subject='Question 4 about Canvas assignment 11')])
        self.assertIn('Local email draft',out['typed-email']['text'])
        self.assertEqual(out['foreign']['requests'],[read,review])
        self.assertIn('The syllabus review was unavailable or canceled.',out['foreign']['text'])
        self.assertEqual(out['cleared']['requests'],[read,dict(cancel=True)])
        self.assertEqual(out['setup-before']['requests'],[read])
        self.assertEqual(out['setup-during']['requests'],[read,review,dict(cancel=True)])
        self.assertNotIn('Old instructor',out['setup-during']['text'])
        self.assertEqual(out['canvas-before']['requests'], [read])
        self.assertEqual(out['canvas-during']['requests'], [read, review])
        self.assertNotIn('Old instructor', out['canvas-during']['text'])

    def test_cancel_or_change_instructor_retires_previous_draft_without_dispatch(self):
        path=Path(__file__).resolve().parents[1]/'ui/app.js'
        driver=_DRIVER.split('(async()=>{')[0]+r"""
(async()=>{
 const out={};
 for(const mode of ["refresh","refresh-same","refresh-section","refresh-canceled","refresh-foreign","refresh-invalid","discard","alternate","typed-course-cancel","cancel-before-roster","retry","retire-on-account","typed-choice","typed-choice-stale","typed-review-edited","typed-review-declined","typed-alternate","signoff","signoff-forgotten","signoff-chat","signoff-forgotten-whitespace","signoff-correction"]){
  const calls=[],origin="https://school.example.test", ticket="a".repeat(32);
  const roster=[{name:"First",address:"first@example.test",section_id:"1"},{name:"Second",address:"second@example.test",section_id:"2"}];
  if(mode==="typed-alternate"){
    roster[0].name=roster[1].name="Same Name";
    roster[0].section_id=null;
  }
  const contacts=[{address:"second@example.test",line:7,excerpt:null},{address:"second@example.test",line:3,excerpt:null}];
  if(mode==="typed-choice")roster.unshift({name:"No address",address:null,section_id:"2"});
  const bridge={messageHandlers:{canvasAssignment:{postMessage:async r=>{
    calls.push(r);
    if(r.course_clue)return {profile:"canvas-discover-courses-v1",origin,course_clue:r.course_clue,coverage_complete:false,
      matches:r.course_clue==="WRONG" ? [] : [{course_id:"82",code:"ACCT",name:"Accounting"}]};
    if(r.syllabus_course_id)return {profile:"canvas-discover-syllabus-v1",origin,course_id:"82",contacts,
      teachers:roster,student_sections:["2"],draft_ticket:ticket,resource_sha256:"b".repeat(64)};
    if(r.refresh_professor_ticket){
      if(mode==="refresh-canceled")return null;
      if(mode==="refresh-section")roster[0]={...roster[0],section_id:"2"};
      else if(mode!=="refresh-same")roster[0]={name:"Replacement",address:"new@example.test",section_id:"2"};
      return {profile:"canvas-discover-syllabus-v1",origin,course_id:mode==="refresh-foreign"?"99":"82",
        contacts:mode==="refresh-invalid"?[{address:"new@example.test",line:1,excerpt:"Malformed refresh evidence"}]:contacts,
        teachers:roster,student_sections:["2"],draft_ticket:"c".repeat(32),resource_sha256:"b".repeat(64)};
    }
    if(r.message_subject && mode==="typed-review-declined")return null;
    if(r.draft_ticket)return {profile:"canvas-local-professor-draft-v1",to:roster[r.teacher_index].address,
      course_id:"82",subject:r.message_subject,body:r.message_body};
    return null;
  }}}};
  const p=await boot(bridge,"canvas"),transcript=p.get("chat-transcript");
  const walk=n=>[n,...n.children.flatMap(walk)];
  const button=t=>walk(transcript).find(n=>n.listeners.click && n.textContent.startsWith(t));
  const send=async t=>{p.get("chat-text").value=t;await p.run("sendChat({preventDefault(){}})");};
  if(mode==="typed-course-cancel"){
    await send("Email my professor");await send("Cancel my professor email");await send("Course: ACCT");
    out[mode]={calls,text:transcript.textContent};
    continue;
  }
  if(mode==="retry"){
    await send("Email my WRONG professor that I will miss class.");
    const retry=button("Try another course");
    await retry.listeners.click();await retry.listeners.click();
    const before=calls.slice();
    await send("Course: ACCT");
    await button("ACCT · Accounting").listeners.click();
    await button("Draft to First").listeners.click();
    await button("Review local draft").listeners.click();
    out[mode]={calls,before,text:transcript.textContent};
    continue;
  }
  await send("Email my ACCT professor that I will miss class.");
  if(mode.startsWith("typed-choice")){
    if(mode==="typed-choice-stale")await p.run("clearChat()");
    await send("Choose Canvas instructor two");
    await send("Choose Canvas course six");
    const before=calls.slice();
    await send("Choose Canvas course one.");
    if(mode==="typed-choice"){
      await send("Choose Canvas course one");
      await send("Choose Canvas instructor two.");
      await send("Choose Canvas instructor one");
      await button("Review local draft").listeners.click();
    }
    out[mode]={calls,before,text:transcript.textContent};
    continue;
  }
  const chosen=button("ACCT · Accounting");
  if(mode==="cancel-before-roster"||mode==="retire-on-account"){
    await send(mode==="retire-on-account"?"Disconnect Gmail":"Cancel my professor email");await chosen.listeners.click();
    out[mode]={calls,text:transcript.textContent,cleared:chosen.disabled};continue;
  }
  await chosen.listeners.click();
  await button(mode==="typed-alternate"?"Draft to Same Name <first":"Draft to First").listeners.click();
  const old=button("Review local draft"), body=old.parent.children.at(-2);
  if(mode.startsWith("refresh")){
    if(mode!=="refresh-canceled")old.parent.children.at(-3).value="";
    body.value="Edited before refresh.";
    if(mode==="refresh-same")await send("Refresh Canvas instructor records.");
    else await button("Refresh Canvas instructor records").listeners.click();
    await old.listeners.click();
    await button("Draft to First").listeners.click();
    const before=calls.slice();
    if(mode==="refresh"){
      await button("Draft to Replacement").listeners.click();
      await send("Professor draft subject: Fresh subject");
      await send("Review my professor draft");
    }
    if(mode==="refresh-canceled"||mode==="refresh-foreign"||mode==="refresh-invalid"){
      await send("Recover unsent professor wording");
    }
    out[mode]={calls,before,text:transcript.textContent,retired:old.disabled,wording:body.value};
    continue;
  }
  if(mode.startsWith("signoff")){
    if(mode==="signoff-correction"){
      const original=body.value, writes=[];
      let signoff={status:"professor-signoff",text:"Best, Alex",id:"00000000-0000-4000-8000-000000000001",
        store_epoch:"00000000-0000-4000-8000-000000000002"};
      p.handlers["professor-email-signoff"]=()=>signoff;
      p.handlers["professor-email-signoff-correct"]=q=>{
        writes.push(q);
        signoff={...signoff,text:q.new_text,id:"00000000-0000-4000-8000-000000000003"};
        return {status:"professor-signoff-replaced",text:q.new_text};
      };
      const correct=()=>send("Replace reviewed professor email sign-off: Regards, Alex");
      await correct();
      if(writes.length)throw Error("Correction without review");
      await send("Review saved professor email sign-off");
      await send("Add reviewed professor email sign-off");
      if(!body.value.endsWith("Best, Alex"))throw Error("Earlier sign-off was not applied");
      await send("Review saved professor email sign-off");
      await correct();
      if(body.value!==original)throw Error("Correction did not preserve the original draft");
      await send("Review saved professor email sign-off");
      await send("Add reviewed professor email sign-off");
      await old.listeners.click();
      out[mode]={calls,writes,original};
      continue;
    }
    let reads=0;
    p.handlers["professor-email-signoff"]=()=>++reads===3 && mode.startsWith("signoff-forgotten")
      ? {status:"professor-signoff-missing"}
      : {status:"professor-signoff",text:"Best, Alex",id:"00000000-0000-4000-8000-000000000001",
         store_epoch:"00000000-0000-4000-8000-000000000002"};
    const original=body.value;
    if(mode==="signoff-chat") {
      await send("Add reviewed professor email sign off");
      if(reads || body.value!==original) throw Error("Sign-off applied without review");
      await send("Review saved professor email sign off.");
    } else await button("Review saved professor email sign-off").listeners.click();
    const previewBody=body.value;
    if(mode==="signoff-chat") await send("Add reviewed professor email sign-off.");
    else await button("Add this sign-off").listeners.click();
    if(mode==="signoff-forgotten-whitespace")body.value+="  \n";
    await old.listeners.click();
    out[mode]={calls,reads,original,previewBody,body:body.value};
    continue;
  }
  if(mode.startsWith("typed-review")){
    await send("Professor draft subject: Attendance");
    await send("Professor draft body: Revised wording.");
    await send("Review my professor draft");
    await send("Review my professor draft");
    await old.listeners.click();
    out[mode]={calls,text:transcript.textContent};continue;
  }
  const firstEvidence=old.parent.textContent;
  body.value="Old draft edit";
  if(mode==="typed-alternate")await send("Choose another Canvas instructor");
  else await button(mode==="discard"?"Cancel this email draft":"Choose another instructor").listeners.click();
  await old.listeners.click();
  const cleared=body.value==="" && old.disabled;
  if(mode==="alternate"||mode==="typed-alternate"){
    await button(mode==="typed-alternate"?"Draft to Same Name <second":"Draft to Second").listeners.click();
    if(mode==="typed-alternate")await send("Review my professor draft");
    else await button("Review local draft").listeners.click();
  }
  out[mode]={calls,text:transcript.textContent,cleared,firstEvidence};
 }
 process.stdout.write(JSON.stringify(out));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
"""
        ran=subprocess.run(['node','-e',driver,str(path)],capture_output=True,text=True,timeout=10)
        self.assertEqual(ran.returncode,0,ran.stderr)
        out=json.loads(ran.stdout)
        discover=[dict(course_clue='ACCT'),dict(syllabus_course_id='82')]
        refresh = discover + [dict(refresh_professor_ticket='a'*32)]
        self.assertEqual(out['refresh']['before'],refresh)
        self.assertEqual(out['refresh']['calls'],refresh+[dict(draft_ticket='c'*32,teacher_index=0,
            message_subject='Fresh subject',message_body='Edited before refresh.')])
        self.assertIn('To: new@example.test',out['refresh']['text'])
        for mode in ('refresh-same','refresh-section'):
            self.assertEqual(out[mode]['calls'],refresh)
            self.assertTrue(out[mode]['retired'])
        self.assertIn('previous instructor record appears in the refreshed results',out['refresh-same']['text'])
        for mode in ('refresh','refresh-section'):
            self.assertIn('previous instructor record did not appear',out[mode]['text'])
            self.assertIn('Canvas results may be incomplete',out[mode]['text'])
        for mode in ('refresh-canceled','refresh-foreign','refresh-invalid'):
            self.assertEqual(out[mode]['calls'],refresh)
            self.assertTrue(out[mode]['retired'])
            self.assertEqual(out[mode]['wording'],'Edited before refresh.')
            self.assertIn('A fresh Canvas recipient was unavailable',out[mode]['text'])
            self.assertIn('Which course?',out[mode]['text'])
            self.assertNotIn('Finish or cancel the current professor draft',out[mode]['text'])
        self.assertNotIn('Malformed refresh evidence',out['refresh-invalid']['text'])
        self.assertNotIn('Draft to Replacement',out['refresh-invalid']['text'])
        for mode in ('typed-review-edited','typed-review-declined'):
            self.assertEqual(out[mode]['calls'],discover+[
                dict(draft_ticket='a'*32,teacher_index=0,message_subject='Attendance',
                     message_body='Revised wording.')])
        self.assertIn('To: first@example.test',out['typed-review-edited']['text'])
        self.assertIn('unavailable or canceled',out['typed-review-declined']['text'])
        self.assertNotIn('Local email draft',out['typed-review-declined']['text'])
        self.assertEqual(out['typed-alternate']['calls'],out['alternate']['calls'])
        self.assertTrue(out['typed-alternate']['cleared'])
        first = out['typed-alternate']['firstEvidence']
        self.assertIn('To: Same Name <first@example.test>',first)
        self.assertIn('The instructor record has no section.',first)
        self.assertIn('The reviewed Canvas syllabus lists other addresses.',first)
        self.assertNotIn('second@example.test',first)
        self.assertIn('To: Same Name <second@example.test>',out['typed-alternate']['text'])
        self.assertIn('Section 2 matches your returned enrollment.',out['typed-alternate']['text'])
        self.assertIn('The address appears in the Canvas syllabus at line 3.',out['typed-alternate']['text'])
        self.assertEqual(out['discard']['calls'],discover+[dict(cancel=True)])
        self.assertTrue(out['discard']['cleared'])
        self.assertIn('Draft canceled',out['discard']['text'])
        self.assertEqual(out['alternate']['calls'],discover+[dict(draft_ticket='a'*32,teacher_index=1,
                         message_subject='Class message',message_body='I will miss class.')])
        self.assertTrue(out['alternate']['cleared'])
        self.assertIn('To: second@example.test',out['alternate']['text'])
        self.assertEqual(out['cancel-before-roster']['calls'],[dict(course_clue='ACCT'),dict(cancel=True)])
        self.assertTrue(out['cancel-before-roster']['cleared'])
        self.assertIn('Professor lookup canceled',out['cancel-before-roster']['text'])
        self.assertEqual(out['retire-on-account']['calls'],
                         [dict(course_clue='ACCT'),dict(cancel=True),dict(gmail_action='disconnect')])
        self.assertTrue(out['retire-on-account']['cleared'])
        self.assertEqual(out['retry']['before'],[dict(course_clue='WRONG'),dict(cancel=True)])
        self.assertEqual(out['retry']['calls'],out['retry']['before']+discover+
                         [dict(draft_ticket='a'*32,teacher_index=0,message_subject='Class message',
                               message_body='I will miss class.')])
        self.assertIn('To: first@example.test',out['retry']['text'])
        self.assertEqual(out['typed-choice']['before'],[dict(course_clue='ACCT')])
        self.assertEqual(out['typed-choice']['calls'],discover+
                         [dict(draft_ticket='a'*32,teacher_index=2,message_subject='Class message',
                               message_body='I will miss class.')])
        self.assertIn('To: second@example.test',out['typed-choice']['text'])
        self.assertEqual(out['typed-choice-stale']['calls'],[dict(course_clue='ACCT'),dict(cancel=True)])
        self.assertNotIn('Local email draft',out['typed-choice-stale']['text'])
        self.assertEqual(out['typed-course-cancel']['calls'],[])
        self.assertIn('Email request canceled',out['typed-course-cancel']['text'])

        for mode in ('signoff', 'signoff-forgotten', 'signoff-chat', 'signoff-forgotten-whitespace'):
            case = out[mode]
            self.assertEqual(case['reads'], 3)
            self.assertEqual(case['previewBody'], case['original'])
        self.assertEqual(out['signoff']['calls'][-1]['message_body'],
                         out['signoff']['original'].strip() + '\n\nBest, Alex')
        self.assertEqual(out['signoff-chat']['calls'], out['signoff']['calls'])
        self.assertEqual(out['signoff-forgotten']['calls'], out['signoff']['calls'][:-1])
        self.assertEqual(out['signoff-forgotten']['body'], out['signoff-forgotten']['original'])
        correction = out['signoff-correction']
        self.assertEqual(correction['writes'], [{
            'cmd': 'professor-email-signoff-correct', 'text': 'Best, Alex', 'new_text': 'Regards, Alex',
            'id': '00000000-0000-4000-8000-000000000001', 'store_epoch': '00000000-0000-4000-8000-000000000002',
        }])
        self.assertEqual(correction['calls'][-1]['message_body'],
                         correction['original'].strip() + '\n\nRegards, Alex')
        spaced = out['signoff-forgotten-whitespace']
        self.assertEqual(spaced['calls'], out['signoff']['calls'][:-1])
        self.assertEqual(spaced['body'], spaced['original'] + '  \n')

    def test_same_named_courses_keep_distinct_id_choices_and_no_automatic_read(self):
        path = Path(__file__).resolve().parents[1]/'ui/app.js'
        driver = _DRIVER.split('(async()=>{')[0] + r'''
(async()=>{
 const report={};
 for(const mode of ["same-title","same-id","no-title"]){
  const requests=[];
  const bridge={messageHandlers:{canvasAssignment:{postMessage:async r=>{
   requests.push(r);
   if(r.course_clue)return {profile:"canvas-discover-courses-v1",course_clue:"ACCT",
    origin:"https://school.example.test",coverage_complete:false,matches:[
     {course_id:"82",code:"ACCT 2301",name:"Accounting"},
     {course_id:mode==="same-id"?"82":"83",code:mode==="no-title"?"":"acct  2301",
      name:mode==="no-title"?"":"ACCOUNTING"}]};
   return null;
  }}}};
  const p=await boot(bridge,"canvas");
  const prompt="Could you please email my ACCT instructor and let them know that I may be late?";
  const intent=p.run("professorEmailIntent("+JSON.stringify(prompt)+")");
  p.get("chat-text").value=prompt;
  await p.run("sendChat({preventDefault(){}})");
  const transcript=p.get("chat-transcript");
  const walk=n=>[n,...n.children.flatMap(walk)];
  const buttons=walk(transcript).filter(n=>n.listeners.click);
  const labels=buttons.map(n=>n.textContent);
  const readsBeforeChoice=requests.length;
  if(buttons.length>1)await buttons[1].listeners.click();
  report[mode]={requests,readsBeforeChoice,labels,intent,text:transcript.textContent};
 }
 process.stdout.write(JSON.stringify(report));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
'''
        ran=subprocess.run(['node','-e',driver,str(path)],capture_output=True,text=True,timeout=10)
        self.assertEqual(ran.returncode,0,ran.stderr)
        report=json.loads(ran.stdout)
        for mode,result in report.items():
            with self.subTest(mode=mode):
                self.assertEqual(result['intent'],dict(clue='ACCT',wording='I may be late?'))
                self.assertEqual(result['readsBeforeChoice'],1)
                expected=[dict(course_clue='ACCT')]
                if mode == 'same-id':
                    self.assertEqual(result['labels'],[])
                    self.assertIn('Canvas course discovery was unavailable',result['text'])
                else:
                    expected.append(dict(syllabus_course_id='83'))
                    if mode == 'same-title':
                        self.assertEqual(result['labels'],['ACCT 2301 · Accounting · Canvas course 82',
                                                           'acct  2301 · ACCOUNTING · Canvas course 83'])
                        self.assertIn('Check the Canvas course ID before choosing.',result['text'])
                    else:
                        self.assertEqual(result['labels'],['ACCT 2301 · Accounting','Canvas course 83'])
                self.assertEqual(result['requests'],expected)

    def test_chat_distinguishes_acceptance_and_uncertainty_without_dispatching(self):
        path = Path(__file__).resolve().parents[1]/'ui/app.js'
        for status, message in (('gmail-accepted', 'Gmail accepted the email. Message ID: synthetic-id'),
                                ('gmail-already-accepted', 'No additional email was submitted. Original message ID: synthetic-id'),
                                ('gmail-outcome-unavailable', 'The local Gmail outcome could not be checked.'),
                                ('gmail-journal-missing', 'No local outcome was found for this exact email and sender. Check Sent before trying again.'),
                                ('invalid-receipt', 'Check Sent before trying again.'),
                                ('outcome-unknown', 'Check Sent before trying again.')):
            with self.subTest(status=status):
                ran = subprocess.run(['node','-e',DRIVER,str(path)],capture_output=True,text=True,timeout=10,
                                     env=dict(os.environ, TEST_GMAIL_RESULT=status))
                self.assertEqual(ran.returncode, 0, ran.stderr)
                report = json.loads(ran.stdout)
                self.assertIn(message, report['discovery'])
                if status == 'invalid-receipt':
                    self.assertNotIn('unsafe receipt', report['discovery'])
                    self.assertNotIn('Gmail accepted the email.', report['discovery'])
                    self.assertIn('Recheck saved Gmail outcome', report['discovery'])
                self.assertEqual(len(report['discoveryCalls']), 3)
                self.assertNotIn('human_confirmed', report['discoveryCalls'][-1])

    def test_unknown_send_can_recover_exact_wording_for_outcome_only(self):
        path = Path(__file__).resolve().parents[1] / 'ui/app.js'
        for mode in ('accepted', 'clear', 'new-send', 'wrong-recipient'):
            with self.subTest(mode=mode):
                ran = subprocess.run(['node', '-e', DRIVER, str(path)], capture_output=True, text=True,
                                     timeout=10, env=dict(os.environ, TEST_GMAIL_RESULT='outcome-unknown',
                                                          TEST_GMAIL_RECHECK=mode))
                self.assertEqual(ran.returncode, 0, ran.stderr)
                result = json.loads(ran.stdout)
                if mode == 'clear':
                    self.assertEqual(len([row for row in result['discoveryCalls'] if not row.get('cancel')]), 3)
                    self.assertIn('No professor email outcome is available to recheck', result['discovery'])
                    continue
                if mode == 'wrong-recipient':
                    self.assertEqual(len(result['discoveryCalls']), 5)
                    self.assertIn('Canvas could not confirm the original recipient from these records.', result['discovery'])
                    continue
                self.assertEqual(len(result['discoveryCalls']), 6)
                original, recheck = result['discoveryCalls'][2], result['discoveryCalls'][-1]
                self.assertEqual(recheck, dict(original, draft_outcome_only=True))
                self.assertIn('The exact wording is locked', result['discovery'])
                if mode == 'accepted':
                    self.assertIn('Original message ID: synthetic-id', result['discovery'])
                else:
                    self.assertIn('Gmail returned an unrecognized result', result['discovery'])
                    self.assertNotIn('synthetic-id', result['discovery'])

    def test_professor_topic_fills_subject_without_inventing_a_message(self):
        path = Path(__file__).resolve().parents[1]/'ui/app.js'
        anchor = ' await review.listeners.click();'
        self.assertEqual(DRIVER.count(anchor),1)
        driver = DRIVER.replace(anchor, """
 await review.listeners.click();
 if(discoveryCalls.length!==2)throw Error("Empty draft dispatched");
 body.value="I would like to check my options.";
"""+anchor)
        ran = subprocess.run(['node','-e',driver,str(path)],capture_output=True,text=True,timeout=10,
                             env=dict(os.environ, TEST_PROFESSOR_PROMPT='Draft an email to my ACCT professor about Office hours'))
        self.assertEqual(ran.returncode,0,ran.stderr)
        report=json.loads(ran.stdout)
        self.assertEqual(report['beforeDraft'],dict(subject='Office hours',body='',requests=2))
        self.assertEqual(report['discoveryCalls'][-1],dict(draft_ticket='d'*32,teacher_index=0,
                         message_subject='Office hours',message_body='I would like to check my options.',draft_local_only=True))

    def test_message_purpose_is_not_a_course(self):
        path = Path(__file__).resolve().parents[1]/'ui/app.js'
        anchor = " const walk=node=>[node,...node.children.flatMap(walk)];"
        driver = DRIVER.replace(anchor, """
 if(discoveryCalls.length)throw Error("Provider request before course selection");
 discovery.get("chat-text").value="Course: ACCT";
 await discovery.run("sendChat({preventDefault(){}})");
"""+anchor)
        result = subprocess.run(['node','-e',driver,str(path)], capture_output=True, text=True,
                                timeout=10, env=dict(os.environ,
                                    TEST_PROFESSOR_PROMPT='Email my professor for an extension'))
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data['beforeDraft'], dict(subject='an extension',body='',requests=2))
        self.assertEqual(data['discoveryCalls'], [dict(course_clue='ACCT'), dict(syllabus_course_id='82')])

    def test_postfixed_course_names_keep_the_message_and_review_boundary(self):
        path = Path(__file__).resolve().parents[1]/'ui/app.js'
        forms = (
            ('Email my professor in ACCT 2301 that I may be late.', 'ACCT 2301', False),
            ('Write an email to my instructor from my Accounting class saying I may be late.', 'ACCOUNTING', True),
            ('Send my professor an email for ACCT-2301 and tell them that I may be late.', 'ACCT-2301', False),
        )
        for prompt, clue, draft_only in forms:
            with self.subTest(prompt=prompt):
                result = subprocess.run(['node','-e',DRIVER,str(path)], capture_output=True, text=True,
                                        timeout=10, env=dict(os.environ, TEST_PROFESSOR_PROMPT=prompt))
                self.assertEqual(result.returncode, 0, result.stderr)
                data = json.loads(result.stdout)
                draft = dict(draft_ticket='d'*32, teacher_index=0, message_subject='Class message',
                             message_body='I may be late.')
                if draft_only:
                    draft['draft_local_only'] = True
                self.assertEqual(data['discoveryCalls'], [dict(course_clue=clue), dict(syllabus_course_id='82'), draft])
                self.assertEqual(data['beforeDraft']['requests'], 2)

    def test_draft_only_request_survives_course_clarification(self):
        path = Path(__file__).resolve().parents[1]/'ui/app.js'
        anchor = " const walk=node=>[node,...node.children.flatMap(walk)];"
        self.assertEqual(DRIVER.count(anchor),1)
        clarified = DRIVER.replace(anchor, """
 if(discoveryCalls.length!==0)throw Error("Lookup before course selection");
 discovery.get("chat-text").value="Course: ACCT";
 await discovery.run("sendChat({preventDefault(){}})");
"""+anchor)
        wording = 'I may arrive late.'
        for driver, prompt, unexpected_send in (
            (DRIVER,'Draft an email to my ACCT professor that '+wording,''),
            (clarified,'Write an email to my professor that '+wording,''),
            (clarified,'Draft an email to my professor that '+wording,'gmail-accepted'),
        ):
            with self.subTest(prompt=prompt, unexpected_send=unexpected_send):
                ran = subprocess.run(['node','-e',driver,str(path)],capture_output=True,text=True,timeout=10,
                                     env=dict(os.environ, TEST_PROFESSOR_PROMPT=prompt,TEST_GMAIL_RESULT=unexpected_send))
                self.assertEqual(ran.returncode,0,ran.stderr)
                report=json.loads(ran.stdout)
                self.assertEqual(report['discoveryCalls'], [
                    {'course_clue':'ACCT'},{'syllabus_course_id':'82'},
                    {'draft_ticket':'d'*32,'teacher_index':0,'message_subject':'Class message',
                     'message_body':wording,'draft_local_only':True}])
                self.assertEqual('Local email draft' in report['discovery'],not unexpected_send)
                self.assertNotIn('Gmail accepted the email',report['discovery'])

    def test_plain_language_course_title_carries_wording_into_local_review(self):
        path = Path(__file__).resolve().parents[1]/'ui/app.js'
        wording = 'I can’t make it to class next Wednesday.'
        prompt = 'Send my accounting professor an email that ' + wording
        ran = subprocess.run(['node','-e',DRIVER,str(path)], capture_output=True, text=True, timeout=10,
                             env=dict(os.environ, TEST_PROFESSOR_PROMPT=prompt))
        self.assertEqual(ran.returncode, 0, ran.stderr)
        report = json.loads(ran.stdout)
        self.assertEqual(report['beforeDraft'], dict(subject='Class message', body=wording, requests=2))
        self.assertEqual(report['discoveryCalls'], [
            {'course_clue': 'ACCOUNTING'}, {'syllabus_course_id': '82'},
            {'draft_ticket': 'd'*32, 'teacher_index': 0, 'message_subject': 'Class message',
             'message_body': wording}])
        self.assertIn('Class date and time have not been checked.', report['discovery'])
        self.assertIn('Local email draft', report['discovery'])

    def test_calendar_check_is_explicit_and_leaves_the_draft_unchanged(self):
        path = Path(__file__).resolve().parents[1]/'ui/app.js'
        wording = 'I cannot make it next Wednesday.'
        ran = subprocess.run(['node','-e',DRIVER,str(path)], capture_output=True, text=True, timeout=10,
                             env=dict(os.environ, TEST_CALENDAR='1',
                                      TEST_PROFESSOR_PROMPT='Send my accounting professor an email that ' + wording))
        self.assertEqual(ran.returncode, 0, ran.stderr)
        report = json.loads(ran.stdout)
        self.assertEqual(report['beforeDraft']['afterCalendar'], wording)
        self.assertEqual(report['discoveryCalls'][2], {'draft_ticket': 'd'*32, 'calendar_day': '2030-02-06', 'teacher_index': 0})
        self.assertEqual(report['discoveryCalls'][3]['message_body'], wording)
        self.assertIn('Course meeting', report['discovery'])
        self.assertIn('Suggestions use the Canvas course time zone (America/Chicago).', report['discovery'])
        self.assertIn('Calendar coverage is partial', report['discovery'])

    def test_explicit_date_choice_edits_only_the_unambiguous_relative_phrase(self):
        path = Path(__file__).resolve().parents[1]/'ui/app.js'
        wording = 'I cannot make it next Wednesday.'
        revised = 'I cannot make it Wednesday, February 6, 2030.'
        ran = subprocess.run(['node','-e',DRIVER,str(path)], capture_output=True, text=True, timeout=10,
                             env=dict(os.environ, TEST_CALENDAR='use',
                                      TEST_PROFESSOR_PROMPT='Send my accounting professor an email that ' + wording))
        self.assertEqual(ran.returncode, 0, ran.stderr)
        report = json.loads(ran.stdout)
        self.assertEqual(report['beforeDraft']['afterCalendar'], wording)
        self.assertEqual(report['beforeDraft']['afterDateChoice'], revised)
        self.assertEqual(report['discoveryCalls'][3]['message_body'], revised)
        self.assertIn('Review the full message before sending', report['discovery'])

    def test_composer_calendar_review_requires_separate_current_date_use(self):
        path = Path(__file__).resolve().parents[1]/'ui/app.js'
        original = 'I cannot make it next Wednesday.'
        revised = 'I cannot make it Wednesday, February 6, 2030.'
        for mode, expected in [('typed', revised), ('typed-invalid', original)]:
            with self.subTest(mode=mode):
                ran = subprocess.run(['node','-e',DRIVER,str(path)], capture_output=True, text=True, timeout=10,
                                     env=dict(os.environ, TEST_CALENDAR=mode,
                                              TEST_PROFESSOR_PROMPT='Email my accounting professor that ' + original))
                self.assertEqual(ran.returncode, 0, ran.stderr)
                report = json.loads(ran.stdout)
                self.assertEqual(report['beforeDraft']['afterCalendar'], original)
                self.assertEqual(report['beforeDraft']['afterDateChoice'], expected)
                self.assertEqual([x['calendar_day'] for x in report['discoveryCalls'] if 'calendar_day' in x],
                                 ['2030-02-06'])
                self.assertEqual(report['discoveryCalls'][-1]['message_body'], expected)

    def test_date_choice_refuses_stale_body_or_mismatched_weekday(self):
        path = Path(__file__).resolve().parents[1]/'ui/app.js'
        for mode, weekday, available, body in (
            ('stale', 'Wednesday', True, 'I cannot make it next Wednesday. Thanks.'),
            ('check', 'Thursday', False, 'I cannot make it next Thursday.'),
        ):
            with self.subTest(mode=mode):
                ran = subprocess.run(['node','-e',DRIVER,str(path)], capture_output=True, text=True,
                    timeout=10, env=dict(os.environ, TEST_CALENDAR=mode,
                        TEST_PROFESSOR_PROMPT='Send my accounting professor an email that I cannot make it next '+weekday+'.'))
                self.assertEqual(ran.returncode, 0, ran.stderr)
                report = json.loads(ran.stdout)
                self.assertEqual(report['beforeDraft']['canUseDate'], available)
                self.assertEqual(report['discoveryCalls'][3]['message_body'], body)

    def test_missing_syllabus_discloses_roster_only_evidence(self):
        path = Path(__file__).resolve().parents[1]/'ui/app.js'
        ran = subprocess.run(['node','-e',DRIVER,str(path)], capture_output=True, text=True, timeout=10,
                             env=dict(os.environ, TEST_MISSING_SYLLABUS='1'))
        self.assertEqual(ran.returncode, 0, ran.stderr)
        report = json.loads(ran.stdout)
        self.assertIn('Canvas supplied no syllabus text.', report['discovery'])
        self.assertIn('Matches a returned section of yours', report['discovery'])
        self.assertNotIn('Address also appears in the syllabus', report['discovery'])
        self.assertEqual(report['discoveryCalls'][2]['teacher_index'], 0)

    def test_chat_requests_exact_ids_and_renders_only_current_native_result(self):
        path = Path(__file__).resolve().parents[1]/'ui/app.js'
        ran = subprocess.run(['node','-e',DRIVER,str(path)],capture_output=True,text=True,timeout=10)
        self.assertEqual(ran.returncode,0,ran.stderr)
        report = json.loads(ran.stdout)
        self.assertEqual(report['discoveryCalls'], [
            {'course_clue': 'ACCT'}, {'syllabus_course_id': '82'},
            {'draft_ticket': 'd'*32, 'teacher_index': 0, 'message_subject': 'Homework 6',
             'message_body': 'Could I ask about the deadline?'}])
        self.assertIn('Local email draft', report['discovery'])
        self.assertIn('Subject: Homework 6', report['discovery'])
        self.assertIn('a@example.test · syllabus line 1', report['discovery'])
        self.assertIn('Professor: a@example.test', report['discovery'])
        self.assertIn('Instructor · Section 3 · a@example.test · Address also appears in the syllabus · Matches a returned section of yours', report['discovery'])
        self.assertIn('/syllabus_body · SHA-256 ' + 'a'*64, report['discovery'])
        self.assertEqual(report['requests'], [{'course_id':'82','assignment_id':'11'}])
        self.assertEqual(report['commands'], ['model-status'])
        self.assertEqual(report['loginCommands'], ['model-status'])
        self.assertEqual(report['connectCalls'], [{'connect':True}])
        self.assertEqual(report['gmailCalls'], [{'gmail_action': 'connect'}])
        self.assertIn('Gmail account status.', report['login'])
        self.assertIn('Canvas status from native.',report['login'])
        self.assertEqual(report['explanationRequests'], [{'course_id':'82','assignment_id':'11','explain':True}])
        self.assertIn('Explain the reasoning.',report['explanation'])
        self.assertIn('Extracted description line 1',report['explanation'])
        self.assertEqual(report['cancellations'], [{'cancel':True}])
        self.assertIn('Show reasoning <without markup>.', report['text'])
        self.assertIn('a'*64, report['text'])
        self.assertIn('native VANCE window', report['absent'])
        self.assertNotIn('WRONG_ASSIGNMENT', report['bad'])
        self.assertNotIn('Show reasoning', report['late'])

    def test_canvas_save_button_requires_matching_native_receipt_and_retires_on_clear(self):
        path = Path(__file__).resolve().parents[1] / 'ui/app.js'
        driver = _DRIVER.split('(async()=>{')[0] + r"""
(async()=>{
 const outcomes={};
 for(const mode of ["saved","declined","changed","retired","no-offer"]){
  const requests=[], held=deferred(), offer="f".repeat(32);
  const source={origin:"https://school.example.test",course_id:"82",assignment_id:"11",
    resource_sha256:"a".repeat(64)};
  const receipt={...source,profile:"canvas-assignment-saved-v1"};
  const p=await boot({messageHandlers:{canvasAssignment:{postMessage:r=>{
   requests.push(r);
   if(r.cancel)return null;
   if(r.assignment_save_ticket){
    if(mode==="retired")return held.promise;
    if(mode==="declined")return null;
    return mode==="changed"?{...receipt,assignment_id:"12"}:receipt;
   }
   return {...source,profile:"canvas-tutoring-text-v1",locator:"/description",text:"Synthetic instructions",
     omitted_link_destinations:0,planning_claims:{title:"Synthetic assignment",due_state:"null",due_at:null},
     assignment_save_ticket:mode==="no-offer"?undefined:offer};
  }}}},"canvas");
  p.get("chat-text").value="Read Canvas assignment 11 in course 82 for planning";
  await p.run("sendChat({preventDefault(){}})");
  const transcript=p.get("chat-transcript");
  const walk=n=>[n,...n.children.flatMap(walk)];
  const button=walk(transcript).find(n=>n.textContent==="Review saving this assignment"&&n.listeners.click);
  const before=requests.slice();
  if(button){
   const pending=button.listeners.click();
   if(mode==="retired"){await flush();await p.run("clearChat()");held.resolve(receipt);}
   await pending;
   await button.listeners.click();
  }
  outcomes[mode]={requests,before,button:!!button,text:transcript.textContent,local:p.calls.map(c=>c.cmd)};
 }
 process.stdout.write(JSON.stringify(outcomes));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
"""
        ran = subprocess.run(['node', '-e', driver, str(path)], capture_output=True, text=True, timeout=10)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        for mode, row in json.loads(ran.stdout).items():
            with self.subTest(mode=mode):
                read = dict(course_id='82', assignment_id='11', planning_preview=True)
                self.assertEqual(row['before'], [read])
                expected = [read] if mode == 'no-offer' else [read, {'assignment_save_ticket': 'f'*32}]
                if mode == 'retired':
                    expected.append({'cancel': True})
                self.assertEqual(row['requests'], expected)
                self.assertEqual(row['button'], mode != 'no-offer')
                self.assertEqual('Assignment saved on this Mac.' in row['text'], mode == 'saved')
                self.assertEqual(row['local'], ['model-status','chat-clear'] if mode == 'retired' else ['model-status'])
