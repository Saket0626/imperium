"""Isolated browser-script lifecycle checks; no browser, model, or accounts."""
import json
from pathlib import Path
import subprocess
import unittest

_DRIVER = r'''
const fs=require('fs'),vm=require('vm');
const code=fs.readFileSync(process.argv[1],'utf8');
class El {
 constructor(){this.children=[];this.listeners={};this.value='';this.disabled=false;this._text='';this.className='';}
 set textContent(v){this._text=String(v);this.children=[];}
 get textContent(){return this._text+this.children.map(x=>x.textContent||'').join(' ');}
 append(...xs){for(const x of xs){x.parent=this;this.children.push(x);}}
 replaceChildren(...xs){this.children=[];this._text='';this.append(...xs);}
 remove(){if(this.parent)this.parent.children=this.parent.children.filter(x=>x!==this);}
 getAttribute(){return null;}
 setAttribute(){} removeAttribute(){} addEventListener(k,f){this.listeners[k]=f;}
}
const state=(s)=>({state:s,provider_key_required:false,model:'synthetic',destination:'loopback',authority:'text-only',tool:'none'});
const deferred=()=>{let resolve;const promise=new Promise(r=>resolve=r);return {promise,resolve};};
const flush=()=>new Promise(setImmediate);
async function boot(webkit, setupAccounts=""){
 const elements=new Map(),calls=[],handlers={},timers=[];
 const get=(id)=>{if(!elements.has(id))elements.set(id,new El());return elements.get(id);};
 const doc={querySelector(s){if(s.includes('imperium-setup-accounts'))return {content:setupAccounts};if(s.startsWith('meta'))return {content:'fixture-token'};return get(s.startsWith("#") ? s.slice(1) : s);},querySelectorAll(){return [];},createElement(){return new El();}};
 const context={document:doc,window:{addEventListener(){},dispatchEvent(){}},CustomEvent:class {constructor(type,detail){this.type=type;this.detail=detail;}},fetch:async (url,o)=>{const b=JSON.parse(o.body);calls.push(b);const result=handlers[b.cmd]?await handlers[b.cmd](b):(b.cmd==='model-status'?state('stopped'):b.cmd==='chat-clear'?{status:'cleared'}:b.cmd==='model-stop'?state('stopped'):{});return {json:async()=>result};},setInterval(){return 1;},clearInterval(){},setTimeout(f){timers.push(f);},TextEncoder,JSON,Date,Error,URL,Blob,Uint8Array,atob};
 if (webkit) context.window.webkit=webkit;
 vm.createContext(context);vm.runInContext(code,context);await flush();
 return {calls,handlers,timers,get,run:s=>vm.runInContext(s,context)};
}
(async()=>{
 const invalid=await boot();await invalid.run('sendChat({preventDefault(){}})');
 const clear=await boot(),cs=deferred();clear.handlers['model-start']=()=>cs.promise;
 clear.get('chat-text').value='Discard this pending message';const cp=clear.run('sendChat({preventDefault(){}})');await flush();
 await clear.run('clearChat()');cs.resolve(state('ready'));await cp;
 const stop=await boot(),ss=deferred();stop.handlers['model-start']=()=>ss.promise;
 stop.get('chat-text').value='Discard on Stop';const sp=stop.run('sendChat({preventDefault(){}})');await flush();
 await stop.run('stopModel()');ss.resolve(state('ready'));await sp;
 const normal=await boot();normal.handlers['model-start']=()=>state('ready');normal.handlers['agent-chat']=()=>({status:'answered',reply:'Actual fixture reply',authority:'text-only',tool:'none'});
 normal.get('chat-text').value='Hello';await normal.run('sendChat({preventDefault(){}})');
 const late=await boot(),lr=deferred();late.run('modelState="ready"');late.handlers['agent-chat']=()=>lr.promise;
 late.get('chat-text').value='Pending model reply';const lp=late.run('sendChat({preventDefault(){}})');await flush();await late.run('clearChat()');lr.resolve({status:'answered',reply:'STALE_SENTINEL',authority:'text-only',tool:'none'});await lp;
 const loading=await boot();loading.handlers['model-start']=()=>state('loading');loading.get('chat-text').value='Pending load';const ldp=loading.run('sendChat({preventDefault(){}})');await flush();await loading.run('clearChat()');for(const f of loading.timers.splice(0))f();await ldp;
 const commands=p=>p.calls.map(x=>x.cmd);
 process.stdout.write(JSON.stringify({invalid:commands(invalid),clear:{commands:commands(clear),state:clear.run('modelState'),busy:clear.run('chatBusy'),text:clear.get('chat-transcript').textContent},stop:{commands:commands(stop),state:stop.run('modelState'),busy:stop.run('chatBusy')},normal:{commands:commands(normal),text:normal.get('chat-transcript').textContent,busy:normal.run('chatBusy')},late:late.get('chat-transcript').textContent,loading:{commands:commands(loading),busy:loading.run('chatBusy')}}));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
'''

class ChatStartupTests(unittest.TestCase):
    def test_saved_canvas_reminder_controls_use_current_row_ticket(self):
        driver = _DRIVER.split("(async()=>{")[0].replace(
            "window:{addEventListener(){},dispatchEvent(){}}",
            "window:{events:new Map(),addEventListener(k,f){this.events.set(k,f);},dispatchEvent(e){this.events.get(e.type)?.();}}",
        ) + r"""
(async()=>{
 const assert=require("node:assert/strict"), native=[], ticket="a".repeat(32);
 const row={ticket,course_id:"82",assignment_id:"11",title:"Homework",due_state:"value",
   due_at:"2030-12-03T14:30:00Z",planning_reviewed:false,planning_summary:null};
 let reminder=null;
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage:async q=>{
   native.push(q);
   if(q.canvas_action==="saved-assignments")return {profile:"canvas-saved-assignments-v1",
     origin:"https://school.example.test",next_ticket:null,items:[row]};
   assert.equal(q.saved_assignment_ticket,ticket);
   if(q.saved_action==="reminder-save")reminder={day:q.day,zone:q.zone};
   if(q.saved_action==="reminder-remove")reminder=null;
   return {profile:"canvas-saved-assignment-reminder-v1",ticket,action:q.saved_action,reminder};
 }}}},"canvas");
 const chat=p.get("chat-transcript"), walk=n=>[n,...n.children.flatMap(walk)];
 const active=label=>walk(chat).find(n=>n.textContent===label && n.listeners.click && !n.disabled);
 const show=()=>p.run("showSavedCanvasAssignments()");
 const brief=()=>{p.get("chat-text").value="Show my daily briefing";return p.run("sendChat({preventDefault(){}})");};
 const switchAccount=()=>p.run('window.dispatchEvent({type:"imperium-canvas-connection-changed"})');
 const payload={status:"answered",tool:"day.reviewed",authority:"read-only-tools",reply:"Reviewed plan",effects:[],data:{effects:[]},
   canvas_reminders:[{title:"Canvas briefing canary",day:"2030-12-02",zone:"America/Chicago"}]};
 p.handlers["local-day-briefing"]=()=>payload;
 await brief();
 assert.match(chat.textContent,/Canvas briefing canary/);
 switchAccount();
 assert.doesNotMatch(chat.textContent,/Canvas briefing canary/);
 const late=deferred();
 p.handlers["local-day-briefing"]=()=>late.promise;
 const pending=brief();
 await flush();
 switchAccount();
 late.resolve(payload);
 await pending;
 assert.doesNotMatch(chat.textContent,/Canvas briefing canary/);
 p.handlers["local-day-briefing"]=()=>payload;
 await show();
 const old=active("Review saving local reminder");
 walk(chat).find(n=>n.type==="date").value="2030-12-02";
 await old.listeners.click();
 assert.match(chat.textContent,/Local reminder for Homework on 2030-12-02/);
 assert.equal(old.disabled,true);
 await old.listeners.click();
 await show();
 await active("Check local reminder").listeners.click();
 await show();
 await brief();
 assert.match(chat.textContent,/Canvas briefing canary/);
 await active("Review removing local reminder").listeners.click();
 assert.doesNotMatch(chat.textContent,/Canvas briefing canary/);
 assert.match(chat.textContent,/Local reminder removed/);
 assert.deepEqual(native.filter(q=>q.saved_action).map(q=>q.saved_action),
   ["reminder-save","reminder-read","reminder-remove"]);
 assert.ok(p.calls.every(q=>["model-status","local-day-briefing"].includes(q.cmd)));
})().catch(error=>{process.stderr.write(error.stack);process.exitCode=1;});
"""
        script = Path(__file__).resolve().parents[1] / "ui/app.js"
        result = subprocess.run(["node", "-e", driver, str(script)], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_sms_setup_expiry_offers_manual_recovery(self):
        driver = _DRIVER.split("(async()=>{")[0] + r"""
(async()=>{
 const assert=require("node:assert/strict"), p=await boot();
 p.run(`let recoveryCalls=0, recoveryNote="";
   const recoveryButton=document.createElement("button");
   wireSMSSetup(recoveryButton,{postMessage:async()=>{
     recoveryCalls++;
     return {status:"texting-link-expired"};
   }},()=>1,message=>{recoveryNote=message;});`);
 await p.run("recoveryButton.listeners.click()");
 assert.match(p.run("recoveryNote"),/expired.*Manage SMS.*Show code/);
 assert.equal(p.run("recoveryCalls"),1);
 assert.equal(p.run("recoveryButton.disabled"),false);
})().catch(error=>{process.stderr.write(error.stack);process.exitCode=1;});
"""
        script = Path(__file__).resolve().parents[1] / "ui/app.js"
        result = subprocess.run(["node", "-e", driver, str(script)], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_reopened_goals_refresh_after_retired_read_and_write(self):
        driver = _DRIVER.split("(async()=>{")[0] + r"""
(async()=>{
 const assert=require("node:assert/strict");
 for (const cmd of ["tracked-goals-list", "tracked-goal-create"]) {
   const p=await boot(), tools=p.get("workspace-tools"), goals=p.get("tracked-goals");
   const rows=p.get("tracked-goal-rows"), old=deferred(), current=deferred();
   const listing="tracked-goals-list";
   const result=title=>({status:"tracked-goals",epoch:"local",
     goals:[{id:"one",title,state:"active",revision:1}]});
   p.handlers[cmd]=()=>old.promise;
   tools.open=goals.open=true;
   const retiring=p.run(`loadTrackedGoals({cmd:"${cmd}"})`);
   await flush();
   tools.open=false;
   await tools.listeners.toggle();
   p.handlers[listing]=()=>current.promise;
   tools.open=true;
   await tools.listeners.toggle();
   goals.open=true;
   await goals.listeners.toggle();
   assert.equal(p.calls.filter(q=>q.cmd===cmd).length,1);
   old.resolve(result("Retired response"));
   await flush();
   assert.equal(rows.textContent,"");
   assert.equal(p.calls.filter(q=>q.cmd===listing).length,cmd===listing?2:1);
   assert.equal(p.get("tracked-goal-refresh").disabled,true);
   current.resolve(result("Current response"));
   await retiring;
   await flush();
   assert.match(rows.textContent,/Current response/);
   const walk=node=>[node,...node.children.flatMap(walk)];
   const oldPause=walk(rows).find(node=>node.textContent==="Pause" && node.listeners.click);
   await p.get("tracked-goal-refresh").listeners.click();
   await oldPause.listeners.click();
   assert.equal(p.calls.filter(q=>q.cmd==="tracked-goal-transition").length,0);
   assert.equal(p.get("tracked-goal-refresh").disabled,false);
 }
})().catch(error=>{process.stderr.write(error.stack);process.exitCode=1;});
"""
        script = Path(__file__).resolve().parents[1] / "ui/app.js"
        result = subprocess.run(["node", "-e", driver, str(script)], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_goal_next_action_tracks_current_prerequisites_and_milestones(self):
        driver = _DRIVER.split("(async()=>{")[0] + r"""
(async()=>{
 const assert=require("node:assert/strict"), p=await boot();
 p.get("workspace-tools").open=p.get("tracked-goals").open=true;
 const listing="tracked-goals-list", rows=p.get("tracked-goal-rows");
 const prerequisite={id:"first",title:"Collect evidence",state:"active",revision:1};
 const goal={id:"second",title:"Write report",state:"active",revision:1,
   dependencies:["first"],criteria:"Deliver report",
   milestones:[{id:"draft",title:"Draft summary",done:false}]};
 p.handlers[listing]=()=>({status:"tracked-goals",epoch:"local",goals:[prerequisite,goal]});
 async function refresh(expected) {
   await p.get("tracked-goal-refresh").listeners.click();
   assert.match(rows.children[1].textContent,expected);
 }
 await refresh(/Suggested next step: Finish prerequisite “Collect evidence”/);
 prerequisite.state="cancelled";
 await refresh(/Suggested next step: Review the cancelled prerequisite/);
 prerequisite.state="completed";
 goal.state="paused";
 await refresh(/Suggested next step: Resume this goal/);
 goal.state="active";
 await refresh(/Suggested next step: Work on “Draft summary”/);
 goal.milestones[0].done=true;
 await refresh(/Suggested next step: Review whether the saved success criteria/);
 goal.state="completed";
 await refresh(/Completed/);
 assert.doesNotMatch(rows.children[1].textContent,/Suggested next step/);
 assert.ok(p.calls.every(q=>["model-status",listing].includes(q.cmd)));
})().catch(error=>{process.stderr.write(error.stack);process.exitCode=1;});
"""
        script = Path(__file__).resolve().parents[1] / "ui/app.js"
        result = subprocess.run(["node", "-e", driver, str(script)], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_personal_memory_dashboard_reads_current_statements_and_discards_closed_view(self):
        driver = _DRIVER.split("(async()=>{")[0] + r"""
(async()=>{
 const assert=require("node:assert/strict"), p=await boot();
 const tools=p.get("workspace-tools"), memory=p.get("personal-memory");
 const rows=p.get("personal-memory-rows"), status=p.get("personal-memory-status");
 const refresh=p.get("personal-memory-refresh"), list="local-memory-list";
 const data={
   status:list,profile:"local-user-statements-launch-v2",store_epoch:"00000000-0000-4000-8000-000000000003",
   scope:"this-local-Imperium-state",authority:"caller-authored-context-only",world_truth:"not-verified",
   completion:"not-tracked",local_change:"none",target_id:null,retention:p.run("localMemoryRetention"),
   model_use:false,external_effects:[],records:[
     {id:"00000000-0000-4000-8000-000000000004",kind:"goal",text:"<Exact saved goal>",selection_proof:"a".repeat(64)}
   ]
 };
 assert.ok(p.calls.every(q=>q.cmd!==list));
 tools.open=memory.open=true;
 p.handlers[list]=()=>data;
 await memory.listeners.toggle();
 assert.match(rows.textContent,/Goal · Completion not tracked.*<Exact saved goal>/);
 assert.equal(status.textContent,"1 saved statement.");
 p.handlers[list]=()=>({...data,records:[]});
 await refresh.listeners.click();
 assert.equal(rows.children.length,0);
 assert.equal(status.textContent,"No saved statements.");
 p.handlers[list]=()=>({status:"rejected"});
 await refresh.listeners.click();
 assert.match(status.textContent,/unavailable/);
 const response=deferred();
 p.handlers[list]=()=>response.promise;
 const pending=refresh.listeners.click();
 assert.equal(refresh.disabled,true);
 tools.open=false;
 tools.listeners.toggle();
 response.resolve(data);
 await pending;
 assert.equal(rows.children.length,0);
 assert.equal(status.textContent,"");
 assert.equal(refresh.disabled,false);
 tools.open=memory.open=true;
 p.handlers[list]=()=>data;
 await p.get("personal-memory-manage").listeners.click();
 assert.equal(tools.open,false);
 assert.match(p.get("chat-transcript").textContent,/Saved local statements.*<Exact saved goal>/);
 assert.ok(p.calls.every(q=>["model-status",list].includes(q.cmd)));
})().catch(error=>{process.stderr.write(error.stack);process.exitCode=1;});
"""
        script = Path(__file__).resolve().parents[1] / "ui/app.js"
        result = subprocess.run(["node", "-e", driver, str(script)], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_appearance_changes_only_after_profile_save_succeeds(self):
        driver = _DRIVER.split("(async()=>{")[0] + r"""
(async()=>{
 const assert=require("node:assert/strict");
 const p=await boot(), theme=p.get("chat-theme"), status=p.get("chat-theme-status");
 const applied=[];
 p.get("html").setAttribute=(key,value)=>applied.push([key,value]);
 const reply=deferred();
 p.handlers["chat-appearance-set"]=()=>reply.promise;
 assert.equal(theme.value,"dark");
 theme.value="light";
 const pending=theme.listeners.change();
 assert.equal(theme.disabled,true);
 assert.deepEqual(applied,[]);
 reply.resolve({status:"saved",theme:"light"});
 await pending;
 assert.equal(theme.value,"light");
 assert.equal(theme.disabled,false);
 assert.deepEqual(applied,[["data-chat-theme","light"]]);
 p.handlers["chat-appearance-set"]=()=>({status:"rejected"});
 theme.value="dark";
 await theme.listeners.change();
 assert.equal(theme.value,"light");
 assert.equal(theme.disabled,false);
 assert.equal(status.textContent,"Could not save appearance.");
 assert.deepEqual(applied,[["data-chat-theme","light"]]);
 assert.deepEqual(JSON.parse(JSON.stringify(p.calls.filter(q=>q.cmd==="chat-appearance-set"))),
                  [{cmd:"chat-appearance-set",theme:"light"},{cmd:"chat-appearance-set",theme:"dark"}]);
})().catch(error=>{process.stderr.write(error.stack);process.exitCode=1;});
"""
        script = Path(__file__).resolve().parents[1] / "ui/app.js"
        result = subprocess.run(["node", "-e", driver, str(script)], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_instructor_cancel_button_retires_pending_native_reply(self):
        driver = _DRIVER.split("(async()=>{")[0] + r"""
(async()=>{
 const assert=require("node:assert/strict"), native=[];
 const entered=deferred(), release=deferred();
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage:async fields=>{
   native.push(fields);
   if(fields.cancel)return null;
   entered.resolve();
   await release.promise;
   return {profile:"canvas-discover-courses-v1",course_clue:"ACCT",origin:"https://school.example.test",
     coverage_complete:false,matches:[{course_id:"82",code:"ACCT",name:"Late course"}]};
 }}}},"canvas");
 const button=p.get("chat-cancel-instructor"), activity=p.get("chat-activity");
 assert.equal(button.hidden,true);
 p.run("pendingProfessorLookup={ticket:chatTicket,instructorOnly:true,busy:false};chatBusy=true;updateCompanionControls()");
 assert.equal(button.hidden,true);
 button.listeners.click();
 assert.deepEqual(native,[]);
 p.run("pendingProfessorLookup=null;chatBusy=false;updateCompanionControls()");
 p.run('addNote("Earlier chat content")');
 p.get("chat-text").value="Who teaches my ACCT class?";
 const pending=p.run("sendChat({preventDefault(){}})");
 await Promise.race([entered.promise,pending.then(()=>{throw Error("No instructor lookup");})]);
 assert.equal(button.hidden,false);
 assert.match(activity.textContent,/Checking Canvas courses/);
 button.listeners.click();
 assert.equal(button.hidden,true);
 assert.equal(activity.textContent,"");
 assert.equal(p.run("chatBusy"),false);
 release.resolve();
 await pending;
 assert.deepEqual(JSON.parse(JSON.stringify(native)),[{course_clue:"ACCT"},{cancel:true}]);
 assert.match(p.get("chat-transcript").textContent,/Earlier chat content.*Instructor lookup canceled/s);
 assert.doesNotMatch(p.get("chat-transcript").textContent,/Late course/);
 assert.ok(p.calls.every(q=>q.cmd==="model-status"));
})().catch(error=>{process.stderr.write(error.stack);process.exitCode=1;});
"""
        script = Path(__file__).resolve().parents[1] / "ui/app.js"
        result = subprocess.run(["node", "-e", driver, str(script)], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_composer_menu_escape_returns_focus_without_dispatch(self):
        driver = _DRIVER.split("(async()=>{")[0] + r"""
(async()=>{
 const assert=require("node:assert/strict"), p=await boot();
 const menu=p.get("composer-add"), summary=p.get("composer-add-summary");
 let focused=0, prevented=0;
 summary.focus=()=>focused++;
 const key=(name, defaultPrevented=false)=>menu.listeners.keydown({
   key:name,defaultPrevented,preventDefault(){prevented++;}
 });
 menu.open=true;
 key("Tab");
 key("Escape",true);
 assert.equal(menu.open,true);
 assert.equal(prevented,0);
 key("Escape");
 assert.equal(menu.open,false);
 assert.equal(focused,1);
 assert.equal(prevented,1);
 key("Escape");
 assert.equal(prevented,1);
 assert.deepEqual(p.calls.map(call=>call.cmd),["model-status"]);
})().catch(error=>{process.stderr.write(error.stack);process.exitCode=1;});
"""
        script = Path(__file__).resolve().parents[1] / "ui/app.js"
        result = subprocess.run(["node", "-e", driver, str(script)], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_composer_picker_cancel_restores_focus_and_preserves_draft(self):
        driver = _DRIVER.split("(async()=>{")[0] + r"""
(async()=>{
 const assert=require("node:assert/strict"), p=await boot();
 const menu=p.get("composer-add"), summary=p.get("composer-add-summary"), text=p.get("chat-text");
 let focused=0, opened=0;
 summary.focus=()=>focused++;
 text.value="Keep this draft";
 const pickers={"attachment":"attachment","canvas-courses":"canvas-courses","canvas":"canvas",
   "message":"message","calendar":"calendar","asr":"asr"};
 for(const [button,file] of Object.entries(pickers)){
   const input=p.get(file+"-file");
   input.click=()=>opened++;
   menu.open=true;
   p.get(button+"-pick").listeners.click();
   assert.equal(menu.open,false);
   input.listeners.cancel();
   assert.equal(focused,opened);
   assert.equal(text.value,"Keep this draft");
   input.listeners.cancel();
   assert.equal(focused,opened);
 }
 const calendar=p.get("calendar-file");
 p.get("calendar-pick").listeners.click();
 p.run("openAttachmentPicker(calendarFile)");
 calendar.listeners.cancel();
 assert.equal(focused,6);
 const attachment=p.get("attachment-file");
 p.get("attachment-pick").listeners.click();
 await p.run("clearChat()");
 attachment.listeners.cancel();
 assert.equal(focused,6);
 assert.deepEqual(p.calls.map(call=>call.cmd),["model-status","chat-clear"]);
})().catch(error=>{process.stderr.write(error.stack);process.exitCode=1;});
"""
        script = Path(__file__).resolve().parents[1] / "ui/app.js"
        result = subprocess.run(["node", "-e", driver, str(script)], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_professor_course_retry_keeps_wording_and_retires_old_review(self):
        driver = _DRIVER.split("(async()=>{")[0] + r"""
(async()=>{
 const assert=require("node:assert/strict"), native=[], origin="https://school.example.test";
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage:async request=>{
   native.push(request);
   const other=request.course_clue==="FIN" || request.syllabus_course_id==="83";
   if(request.course_clue)return {profile:"canvas-discover-courses-v1",origin,course_clue:request.course_clue,
     coverage_complete:false,matches:[other ? {course_id:"83",code:"FIN",name:"Finance"} :
       {course_id:"82",code:"ACCT",name:"Accounting"}]};
   if(request.syllabus_course_id)return {profile:"canvas-discover-syllabus-v1",origin,
     course_id:request.syllabus_course_id,contacts:[],resource_sha256:"a".repeat(64),
     draft_ticket:(other?"c":"b").repeat(32),teachers:[{name:other?"New instructor":"Original instructor",
       address:other?"new@example.test":"old@example.test",section_id:"3"}],student_sections:["3"]};
   return null;
 }}}},"canvas");
 const chat=p.get("chat-transcript"), walk=node=>[node,...node.children.flatMap(walk)];
 const control=label=>walk(chat).find(node=>node.textContent===label && node.listeners.click && !node.disabled);
 const click=label=>control(label).listeners.click();
 const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
 await say("Email my ACCT professor that I missed class");
 await click("ACCT · Accounting");
 await click("Draft to Original instructor <old@example.test> · Section 3");
 const old=control("Review local draft");
 await say("Professor draft subject: Attendance follow-up");
 await say("Professor draft body: Please let me know what I missed.");
 await say("Choose another Canvas course and keep wording");
 assert.equal(old.disabled,true);
 await old.listeners.click();
 assert.ok(native.every(q=>!q.draft_ticket));
 await say("Course: FIN");
 await click("FIN · Finance");
 await say("Review my professor draft");
 assert.ok(native.every(q=>!q.draft_ticket));
 await click("Draft to New instructor <new@example.test> · Section 3");
 assert.match(chat.textContent,/To: New instructor <new@example.test>/);
 await click("Review local draft");
 const drafts=native.filter(q=>q.draft_ticket);
 assert.deepEqual(JSON.parse(JSON.stringify(drafts)),[{draft_ticket:"c".repeat(32),teacher_index:0,
   message_subject:"Attendance follow-up",message_body:"Please let me know what I missed."}]);
 assert.ok(p.calls.every(q=>q.cmd==="model-status"));
})().catch(error=>{process.stderr.write(error.stack);process.exitCode=1;});
"""
        script = Path(__file__).resolve().parents[1] / "ui/app.js"
        result = subprocess.run(["node", "-e", driver, str(script)], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_professor_course_discovery_can_retry_after_native_cancellation(self):
        driver = _DRIVER.split("(async()=>{")[0] + r"""
(async()=>{
 const assert=require("node:assert/strict"), origin="https://school.example.test";
 for(const mode of ["cancel","throw","missing-scope","stale"]){
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage:async q=>{
   calls.push(q);
   if(calls.length===1){
     if(mode==="throw")throw Error("Synthetic Canvas bridge failure");
     if(mode==="missing-scope")return {status:"canvas-course-scope-missing"};
     return null;
   }
   return {profile:"canvas-discover-courses-v1",origin,course_clue:q.course_clue,coverage_complete:false,
     matches:[{course_id:"82",code:"ACCT",name:"Accounting"}]};
 }}}},"canvas");
 const panel=p.get("chat-pending-reviews"), list=p.get("chat-pending-review-list");
 panel.open=true;
 panel.listeners.toggle();
 p.get("chat-text").value="Email my ACCT professor that I missed class";
 await p.run("sendChat({preventDefault(){}})");
 const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
 const reviewSteps=()=>p.run("pendingChatReviewSteps()");
 const retry=walk(chat).find(n=>n._text==="Find Canvas courses again" && n.listeners.click);
 if(mode==="missing-scope"){
   assert.equal(retry,undefined);
   assert.match(chat.textContent,/does not include permission to list courses/);
   continue;
 }
 assert.ok(retry);
 assert.equal(reviewSteps().find(step=>step.label==="Go to Canvas retry")?.control,retry);
 const jump=walk(list).find(n=>n._text==="Go to Canvas retry" && n.listeners.click);
 assert.ok(jump);
 retry.isConnected=true;
 let focused=false;
 retry.focus=()=>{focused=true;};
 await jump.listeners.click();
 assert.equal(focused,true);
 assert.equal(calls.length,1);
 if(mode==="stale"){
   await p.get("open-account-setup").listeners.click();
   await p.get("skip-account-setup").listeners.click();
   await retry.listeners.click();
   assert.equal(calls.length,1);
   assert.ok(!reviewSteps().some(step=>step.label==="Go to Canvas retry"));
   continue;
 }
 await Promise.all([retry.listeners.click(),retry.listeners.click()]);
 assert.deepEqual(JSON.parse(JSON.stringify(calls)),[{course_clue:"ACCT"},{course_clue:"ACCT"}]);
 assert.match(chat.textContent,/ACCT · Accounting/);
 assert.ok(!reviewSteps().some(step=>step.label==="Go to Canvas retry"));
 assert.equal(p.run("chatBusy"),false);
 }
})().catch(error=>{process.stderr.write(error.stack);process.exitCode=1;});
"""
        script = Path(__file__).resolve().parents[1] / "ui/app.js"
        result = subprocess.run(["node", "-e", driver, str(script)], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_professor_syllabus_failure_allows_an_explicit_fresh_read(self):
        driver = _DRIVER.split("(async()=>{")[0] + r"""
(async()=>{
 const assert=require("node:assert/strict"), origin="https://school.example.test";
 for (const mode of ["canceled","failed","setup"]) {
   const requests=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage:async request=>{
     requests.push(request);
     if(request.course_clue)return {profile:"canvas-discover-courses-v1",origin,
       course_clue:request.course_clue,coverage_complete:false,
       matches:[{course_id:"82",code:"ACCT",name:"Accounting"}]};
     if(request.syllabus_course_id) {
       const discoveries=requests.filter(q=>q.course_clue).length;
       const reads=requests.filter(q=>q.syllabus_course_id).length;
       assert.equal(discoveries,reads,"Native syllabus read needs a fresh course choice");
       if(reads===1) {
         if(mode==="failed")throw Error("Synthetic reader unavailable");
         return null;
       }
       return {profile:"canvas-discover-syllabus-v1",origin,course_id:"82",contacts:[],
         resource_sha256:"a".repeat(64),draft_ticket:"b".repeat(32),
         teachers:[{name:"Instructor",address:"teacher@example.test",section_id:"3"}],student_sections:["3"]};
     }
     return null;
   }}}},"canvas");
   const chat=p.get("chat-transcript"), walk=node=>[node,...node.children.flatMap(walk)];
   const course=()=>walk(chat).find(node=>node.textContent==="ACCT · Accounting" && node.listeners.click);
   const read=()=>requests.filter(q=>q.syllabus_course_id).length;
   p.get("chat-text").value="Email my ACCT professor that I missed class";
   await p.run("sendChat({preventDefault(){}})");
   await course().listeners.click();
   const retry=walk(chat).find(node=>node.textContent==="Find Canvas courses again" && node.listeners.click);
   assert.ok(retry);
   assert.equal(course().disabled,true);
   assert.equal(read(),1);
   if(mode==="setup") {
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
     await retry.listeners.click();
     assert.equal(read(),1);
     assert.equal(requests.filter(q=>q.course_clue).length,1);
     assert.match(chat.textContent,/Start a fresh Canvas lookup/);
     continue;
   }
   await Promise.all([retry.listeners.click(),retry.listeners.click()]);
   assert.equal(read(),1);
   assert.equal(requests.filter(q=>q.course_clue).length,2);
   assert.equal(retry.disabled,true);
   await walk(chat).findLast(node=>node.textContent==="ACCT · Accounting" && node.listeners.click).listeners.click();
   const teacher=walk(chat).find(node=>node.textContent==="Draft to Instructor <teacher@example.test> · Section 3");
   await teacher.listeners.click();
   assert.equal(read(),2);
   assert.ok(walk(chat).some(node=>node.value==="I missed class"));
   assert.ok(requests.every(q=>!q.send && !q.approve && !q.draft_ticket));
 }
})().catch(error=>{process.stderr.write(error.stack);process.exitCode=1;});
"""
        script = Path(__file__).resolve().parents[1] / "ui/app.js"
        result = subprocess.run(["node", "-e", driver, str(script)], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_professor_email_without_address_offers_scoped_recovery(self):
        driver = _DRIVER.split("(async()=>{")[0] + r"""
(async()=>{
 const assert=require("node:assert/strict"), requests=[], origin="https://school.example.test";
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage:async request=>{
   requests.push(request);
   if(request.cancel)return null;
   if(request.course_clue)return {profile:"canvas-discover-courses-v1",origin,course_clue:request.course_clue,
     coverage_complete:false,matches:[{course_id:"82",code:"ACCT",name:"Accounting"}]};
   if(request.syllabus_course_id)return {profile:"canvas-discover-syllabus-v1",origin,course_id:"82",
     resource_sha256:"a".repeat(64),contacts:[],omitted_contacts:0,syllabus_unavailable:true,
     teachers:[{name:"Synthetic instructor",address:null,section_id:"3"}],student_sections:["3"]};
   throw Error("Unexpected native operation");
 }}}},"canvas");
 const chat=p.get("chat-transcript"), walk=node=>[node,...node.children.flatMap(walk)];
 const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
 const click=label=>walk(chat).find(node=>node.textContent===label && node.listeners.click).listeners.click();
 await say("Email my ACCT professor that I missed class");
 await click("ACCT · Accounting");
 assert.match(chat.textContent,/Address unavailable/);
 assert.match(chat.textContent,/Canvas did not provide an instructor address that can be reviewed for Gmail/);
 assert.match(chat.textContent,/Review selected browser text instead/);
 assert.doesNotMatch(chat.textContent,/Draft to|Review Gmail/);
 await say("Review my professor draft");
 assert.deepEqual(JSON.parse(JSON.stringify(requests)),[{course_clue:"ACCT"},{syllabus_course_id:"82"}]);
 await click("Try another course");
 assert.match(chat.textContent,/Which course\?.*keep your wording/);
 assert.ok(p.calls.every(q=>q.cmd==="model-status"));
 assert.ok(requests.every(q=>q.course_clue || q.syllabus_course_id || q.cancel));
})().catch(error=>{process.stderr.write(error.stack);process.exitCode=1;});
"""
        script = Path(__file__).resolve().parents[1] / "ui/app.js"
        result = subprocess.run(["node", "-e", driver, str(script)], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_missing_syllabus_requires_explicit_choice_between_teacher_records(self):
        driver = _DRIVER.split("(async()=>{")[0] + r"""
(async()=>{
 const assert=require("node:assert/strict"), native=[], origin="https://school.example.test";
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage:async request=>{
   native.push(request);
   if(request.course_clue)return {profile:"canvas-discover-courses-v1",origin,
     course_clue:"ACCT",coverage_complete:false,matches:[{course_id:"82",code:"ACCT",name:"Accounting"}]};
   if(request.syllabus_course_id)return {profile:"canvas-discover-syllabus-v1",origin,
     course_id:"82",contacts:[],omitted_contacts:0,syllabus_unavailable:true,resource_sha256:"a".repeat(64),draft_ticket:"b".repeat(32),
     teachers:[{name:"Instructor Lee",address:"first@example.test",section_id:"3"},
               {name:"Instructor Lee",address:"second@example.test",section_id:"3"}],student_sections:["3"]};
   throw Error("Unexpected native operation");
 }}}},"canvas");
 const chat=p.get("chat-transcript"), walk=node=>[node,...node.children.flatMap(walk)];
 const click=label=>walk(chat).find(node=>node.textContent===label && node.listeners.click).listeners.click();
 p.get("chat-text").value="Email my ACCT professor";
 await p.run("sendChat({preventDefault(){}})");
 await click("ACCT · Accounting");
 assert.match(chat.textContent,/Canvas supplied no syllabus text/);
 assert.match(chat.textContent,/Draft to Instructor Lee <first@example.test>.*Draft to Instructor Lee <second@example.test>/);
 assert.doesNotMatch(chat.textContent,/What would you like to say/);
 const say=async text=>{
   p.get("chat-text").value=text;
   await p.run("sendChat({preventDefault(){}})");
 };
 await say("Choose Canvas instructor named Instructor Lee.");
 assert.match(chat.textContent,/more than one instructor with that name.*email addresses/);
 await say("Choose Canvas instructor section 3.");
 assert.match(chat.textContent,/This section has more than one instructor/);
 assert.doesNotMatch(chat.textContent,/What would you like to say/);
 await say("Choose Canvas instructor two");
 assert.match(chat.textContent,/What would you like to say/);
 assert.match(chat.textContent,/To: Instructor Lee <second@example.test>/);
 assert.deepEqual(JSON.parse(JSON.stringify(native)),[{course_clue:"ACCT"},{syllabus_course_id:"82"}]);
 assert.ok(p.calls.every(q=>q.cmd==="model-status"));
})().catch(error=>{process.stderr.write(error.stack);process.exitCode=1;});
"""
        script = Path(__file__).resolve().parents[1] / "ui/app.js"
        result = subprocess.run(["node", "-e", driver, str(script)], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_pending_reviews_panel_tracks_current_canvas_choices_and_new_chat(self):
        driver = _DRIVER.split("(async()=>{")[0] + r"""
(async()=>{
 const assert=require("node:assert/strict"), native=[], focused=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage:async request=>{
   native.push(request);
   if(request.course_clue)return {profile:"canvas-discover-courses-v1",origin:"https://school.example.test",
     course_clue:"ACCT",coverage_complete:false,matches:[{course_id:"82",code:"ACCT",name:"Accounting"}]};
   if(request.syllabus_course_id)return {profile:"canvas-discover-syllabus-v1",origin:"https://school.example.test",
     course_id:"82",contacts:[],resource_sha256:"a".repeat(64),draft_ticket:"b".repeat(32),
     teachers:[{name:"Synthetic Professor",address:"instructor@example.test",section_id:"3"}],student_sections:["3"]};
   return null;
 }}}},"canvas");
 const panel=p.get("chat-pending-reviews"), status=p.get("chat-pending-review-status");
 const list=p.get("chat-pending-review-list");
 panel.open=true;
 panel.listeners.toggle();
 assert.match(status.textContent,/no pending reviews/);
 assert.deepEqual(native,[]);
 const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
 await say("Email my professor with subject “Office hours” and message “Can we meet?”");
 assert.match(list.textContent,/Choose a course for the professor email/);
 assert.deepEqual(native,[]);
 await say("Course: ACCT");
 assert.match(list.textContent,/Choose a course from the current Canvas results/);
 assert.doesNotMatch(list.textContent,/Choose a course for the professor email/);
 const count=native.length;
 await say("Show my pending chat reviews");
 assert.match(p.get("chat-transcript").textContent,/Pending chat reviews.*Choose a course from the current Canvas results/);
 assert.equal(native.length,count);
 panel.open=false;
 panel.listeners.toggle();
 assert.equal(list.children.length,0);
 panel.open=true;
 panel.listeners.toggle();
 assert.match(list.textContent,/Choose a course from the current Canvas results/);
 const find=(root,label)=>[root,...root.children.flatMap(function walk(node){return [node,...node.children.flatMap(walk)];})]
   .find(node=>node.textContent===label&&node.listeners.click);
 const courseJump=find(list,"Go to course choices"), course=p.run("pendingProfessorLookup.course[0].control");
 course.isConnected=true;
 course.focus=()=>focused.push("course");
 await courseJump.listeners.click();
 assert.deepEqual(focused,["course"]);
 courseJump.isConnected=true;
 courseJump.focus=()=>focused.push("course jump");
 const keydown=p.get("chat-transcript").listeners.keydown;
 let prevented=0;
 keydown({key:"Enter",target:course,preventDefault(){prevented++;}});
 assert.equal(prevented,0);
 keydown({key:"Escape",target:course,preventDefault(){prevented++;}});
 assert.equal(prevented,1);
 assert.deepEqual(focused,["course","course jump"]);
 assert.equal(native.length,count);
 await course.listeners.click();
 const instructorJump=find(list,"Go to instructor choices"), instructor=p.run("pendingProfessorLookup.instructor[0].control");
 instructor.isConnected=true;
 instructor.focus=()=>focused.push("instructor");
 await instructorJump.listeners.click();
 assert.deepEqual(focused,["course","course jump","instructor"]);
 assert.equal(native.length,count+1);
 await courseJump.listeners.click();
 assert.deepEqual(focused,["course","course jump","instructor"]);
 await p.run("clearChat()");
 keydown({key:"Escape",target:instructor,preventDefault(){prevented++;}});
 assert.equal(prevented,1);
 await instructorJump.listeners.click();
 assert.deepEqual(focused,["course","course jump","instructor"]);
 assert.equal(list.children.length,0);
 assert.match(status.textContent,/no pending reviews/);
 assert.ok(native.slice(count+1).every(request=>request.cancel===true));
})().catch(error=>{process.stderr.write(error.stack);process.exitCode=1;});
"""
        script = Path(__file__).resolve().parents[1] / "ui/app.js"
        result = subprocess.run(["node", "-e", driver, str(script)], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_chat_activity_clears_on_completion_and_new_chat(self):
        driver = _DRIVER.split("(async()=>{")[0] + r"""
(async()=>{
 const assert=require("node:assert/strict");
 const p=await boot();
 p.run('modelState="ready"');
 const activity=p.get("chat-activity");
 assert.equal(activity.textContent,"");
 for(const reset of [false,true]){
   const entered=deferred(), response=deferred();
   p.handlers["agent-chat"]=()=>{entered.resolve();return response.promise;};
   p.get("chat-text").value="Show me a synthetic answer";
   const pending=p.run("sendChat({preventDefault(){}})");
   await Promise.race([entered.promise,pending.then(()=>{throw Error("No chat request");})]);
   assert.match(activity.textContent,/Generating a local reply/);
   if(reset){
     await p.run("clearChat()");
     assert.equal(activity.textContent,"");
   }
   response.resolve({status:"answered",reply:reset?"STALE_ACTIVITY_REPLY":"Current reply",authority:"text-only",tool:"none"});
   await pending;
   assert.equal(activity.textContent,"");
 }
 assert.doesNotMatch(p.get("chat-transcript").textContent,/STALE_ACTIVITY_REPLY/);
 const startup=await boot(), starting=deferred(), ready=deferred(), generating=deferred(), answer=deferred();
 startup.handlers["model-start"]=()=>{starting.resolve();return ready.promise;};
 startup.handlers["agent-chat"]=()=>{generating.resolve();return answer.promise;};
 startup.get("chat-text").value="Start a synthetic conversation";
 const sending=startup.run("sendChat({preventDefault(){}})");
 const startupActivity=startup.get("chat-activity");
 await Promise.race([starting.promise,sending.then(()=>{throw Error("No model startup");})]);
 assert.match(startupActivity.textContent,/Starting local AI/);
 ready.resolve(state("ready"));
 await Promise.race([generating.promise,sending.then(()=>{throw Error("No inference");})]);
 assert.match(startupActivity.textContent,/Generating a local reply/);
 await startup.run("stopModel()");
 assert.equal(startupActivity.textContent,"");
 answer.resolve({status:"answered",reply:"STALE_STOP_REPLY",authority:"text-only",tool:"none"});
 await sending;
 assert.doesNotMatch(startup.get("chat-transcript").textContent,/STALE_STOP_REPLY/);
 assert.equal(startupActivity.textContent,"");
})().catch(error=>{process.stderr.write(error.stack);process.exitCode=1;});
"""
        script = Path(__file__).resolve().parents[1] / "ui/app.js"
        result = subprocess.run(["node", "-e", driver, str(script)], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_explicit_save_of_current_plain_chat_exchange(self):
        driver = _DRIVER.split("(async()=>{")[0] + r"""
(async()=>{
 const assert=require("node:assert/strict"), p=await boot(), token="a".repeat(32);
 p.run('modelState="ready"');
 p.handlers["agent-chat"]=()=>({status:"answered",reply:"Synthetic reply",authority:"text-only",tool:"none",save_token:token});
 p.handlers["agent-chat-save-preview"]=()=>({status:"chat-save-preview",messages:[
   {role:"user",text:"First question"},{role:"assistant",text:"First reply"},
   {role:"user",text:"Synthetic question"},{role:"assistant",text:"Synthetic reply"}]});
 p.handlers["agent-chat-save"]=()=>({status:"chat-turn-saved",save_kind:"retained"});
 const transcript=p.get("chat-transcript"), walk=node=>[node,...node.children.flatMap(walk)];
 const send=async ()=>{
   p.get("chat-text").value="Synthetic question";
   await p.run("sendChat({preventDefault(){}})");
   return walk(transcript).find(node=>node.textContent==="Review conversation to save"&&node.listeners.click);
 };
 const save=await send();
 assert.ok(save);
 await save.listeners.click();
 assert.equal(save.textContent,"Confirm local save");
 assert.match(transcript.textContent,/You: First question.*VANCE: First reply.*You: Synthetic question.*VANCE: Synthetic reply/);
 assert.ok(!p.calls.some(call=>call.cmd==="agent-chat-save"));
 await save.listeners.click();
 assert.deepEqual(p.calls.at(-1),{cmd:"agent-chat-save",token,human_confirmed:true});
 assert.match(transcript.textContent,/Saved to History/);
 const stale=await send();
 await stale.listeners.click();
 await p.run("clearChat()");
 await stale.listeners.click();
 assert.equal(p.calls.filter(call=>call.cmd==="agent-chat-save").length,1);
})().catch(error=>{process.stderr.write(error.stack);process.exitCode=1;});
"""
        script = Path(__file__).resolve().parents[1] / "ui/app.js"
        result = subprocess.run(["node", "-e", driver, str(script)], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_gmail_send_activity_uses_native_read_without_model_or_send(self):
        driver = _DRIVER.split("(async()=>{")[0] + r"""
(async()=>{
 const assert=require("node:assert/strict");
 for (const [configuration, allowed] of [
   ["gmail", true],
   ["google-workspace workspace-gmail-send", true],
   ["google-workspace workspace-gmail-inbox", false],
 ]) {
   const native=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage:async fields=>{
     native.push({...fields});
     return {profile:"gmail-sender-activity-v1",accepted:2,refused:0,unconfirmed:1};
   }}}}, configuration);
   p.get("chat-text").value="Show Gmail send activity";
   await p.run("sendChat({preventDefault(){}})");
   assert.deepEqual(native, allowed ? [{gmail_action:"activity"}] : [], configuration);
   assert.match(p.get("chat-transcript").textContent, allowed ?
     /Accepted by Gmail: 2.*Outcome unconfirmed: 1/s : /Gmail sending configured/);
   assert.deepEqual(p.calls.map(call=>call.cmd),["model-status"]);
 }
})().catch(error=>{process.stderr.write(error.stack);process.exitCode=1;});
"""
        script = Path(__file__).resolve().parents[1] / "ui/app.js"
        result = subprocess.run(["node", "-e", driver, str(script)], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_sms_reply_activity_is_read_only_and_drops_retired_response(self):
        driver = _DRIVER.split("(async()=>{")[0] + r"""
(async()=>{
 const assert=require("node:assert/strict"), p=await boot();
 const activity={status:"texting-reply-activity",accepted:1,delivered:2,undelivered:0,unconfirmed:1};
 p.handlers["texting-reply-activity"]=()=>activity;
 const say=async()=>{p.get("chat-text").value="Show SMS reply activity";await p.run("sendChat({preventDefault(){}})");};
 await say();
 assert.match(p.get("chat-transcript").textContent,/Accepted, delivery pending: 1.*Delivered: 2/s);
 assert.deepEqual(p.calls.map(call=>call.cmd),["model-status","texting-reply-activity"]);
 const delayed=deferred(), entered=deferred();
 p.handlers["texting-reply-activity"]=()=>{entered.resolve();return delayed.promise;};
 const pending=say();
 await Promise.race([entered.promise,pending.then(()=>{throw Error("No activity read");})]);
 p.run("retireSMSContext()");
 delayed.resolve({...activity,delivered:99});
 await pending;
 assert.doesNotMatch(p.get("chat-transcript").textContent,/Delivered:/);
 for(const status of ["texting-disabled","texting-unavailable"]){
   p.handlers["texting-inbox"]=()=>({status:"texting-inbox",
     messages:[{receipt:"synthetic-receipt",body:"Synthetic earlier SMS"}],can_reply:false});
   await p.run("showSMSInbox()");
   assert.match(p.get("chat-transcript").textContent,/Synthetic earlier SMS/);
   p.handlers["texting-reply-activity"]=()=>({status});
   await say();
   assert.doesNotMatch(p.get("chat-transcript").textContent,/Synthetic earlier SMS/);
   assert.match(p.get("chat-transcript").textContent,
     status==="texting-disabled"?/Texting is off/:/SMS requires a configured phone connection/);
 }
})().catch(error=>{process.stderr.write(error.stack);process.exitCode=1;});
"""
        script = Path(__file__).resolve().parents[1] / "ui/app.js"
        result = subprocess.run(["node", "-e", driver, str(script)], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_sms_retention_reads_only_a_count_and_clears_on_stop(self):
        driver = _DRIVER.split("(async()=>{")[0] + r"""
(async()=>{
 const assert=require("node:assert/strict");
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage:()=>{throw Error("native call");}}}},"sms");
 const feedback=p.get("setup-sms-retention-feedback");
 const button=p.get("setup-sms-retention");
 p.handlers["texting-retention"]=()=>({status:"texting-retention",message_bodies:2});
 await button.listeners.click();
 assert.match(feedback.textContent,/Stored incoming SMS bodies: 2 of 30/);
 p.run("retireSMSContext()");
 assert.equal(feedback.textContent,"");
 p.handlers["texting-retention"]=()=>({status:"texting-retention",message_bodies:2,receipt:"PRIVATE"});
 await button.listeners.click();
 assert.equal(feedback.textContent,"Local SMS retention could not be checked.");
 assert.deepEqual(p.calls.map(q=>q.cmd),["model-status","texting-retention","texting-retention"]);
 const say=async()=>{
   p.get("chat-text").value="Show account access";
   await p.run("sendChat({preventDefault(){}})");
 };
 const walk=node=>[node,...node.children.flatMap(walk)];
 const access=()=>p.run("activeAccountAccess");
 const check=card=>walk(card).find(node=>node.textContent==="Check SMS retention");
 await say();
 const old=access(), oldCheck=check(old);
 assert.ok(oldCheck);
 const delayed=deferred();
 p.handlers["texting-retention"]=()=>delayed.promise;
 const pending=oldCheck.listeners.click();
 await flush();
 await say();
 const fresh=access();
 assert.notEqual(fresh,old);
 delayed.resolve({status:"texting-retention",message_bodies:29});
 await pending;
 assert.doesNotMatch(old.textContent,/29 of 30/);
 assert.doesNotMatch(fresh.textContent,/29 of 30/);
 p.handlers["texting-retention"]=()=>({status:"texting-retention",message_bodies:3});
 await check(fresh).listeners.click();
 assert.match(fresh.textContent,/Stored incoming SMS bodies: 3 of 30/);
 p.run("retireSMSContext()");
 assert.doesNotMatch(fresh.textContent,/Stored incoming SMS bodies/);
 assert.deepEqual(p.calls.map(q=>q.cmd),
   ["model-status","texting-retention","texting-retention","texting-retention","texting-retention"]);
 p.handlers["texting-inbox"]=()=>({status:"texting-inbox",
   messages:[{receipt:"retention-case",body:"Synthetic earlier SMS"}],can_reply:false});
 await p.run("showSMSInbox()");
 const transcript=p.get("chat-transcript");
 p.handlers["texting-retention"]=()=>({status:"texting-unavailable",message_bodies:0});
 await check(fresh).listeners.click();
 assert.match(transcript.textContent,/Synthetic earlier SMS/);
 assert.match(fresh.textContent,/Local SMS retention could not be checked/);
 p.handlers["texting-retention"]=()=>({status:"texting-unavailable"});
 await check(fresh).listeners.click();
 assert.doesNotMatch(transcript.textContent,/Synthetic earlier SMS/);
 assert.match(fresh.textContent,/SMS requires a configured phone connection/);

})().catch(error=>{process.stderr.write(error.stack);process.exitCode=1;});
"""
        result = subprocess.run(
            ["node", "-e", driver, str(Path(__file__).resolve().parents[1] / "ui/app.js")],
            text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_professor_recovery_rechecks_sms_before_carrying_wording(self):
        driver = _DRIVER.split('(async()=>{')[0] + r"""
(async()=>{
 const assert=require("node:assert/strict");
 for(const via of ["button","command"]){
   for(const available of [false,true]){
     const p=await boot(null,"canvas gmail");
     p.run('var card=addEntry("chat-assistant","Local draft","RECOVERED_CANARY",""); offerProfessorDraftRecovery(card,chatTicket,"Subject","RECOVERED_CANARY",{keptInChat:true,smsOrigin:{inbound:"r",body:"SMS"}});');
     p.handlers["texting-request-draft"]=()=>available ?
       {status:"texting-chat-draft",inbound:"r",body:"SMS"} : {status:"texting-disabled"};
     if(via==="button"){
       const action=p.run('card.children.find(n=>n.textContent==="Reuse wording in a new local draft")');
       await action.listeners.click();
     }else{
       p.get("chat-text").value="Recover unsent professor wording";
       await p.run("sendChat({preventDefault(){}})");
     }
     assert.deepEqual(p.calls.map(q=>q.cmd),["model-status","texting-request-draft"]);
     assert.equal(p.run("pendingProfessorRecovery"),null);
     assert.equal(p.run("chatBusy"),false);
     if(available){
       assert.equal(p.run("pendingProfessorCourse.wording"),"RECOVERED_CANARY");
     }else{
       assert.equal(p.run("pendingProfessorCourse"),null);
       assert.doesNotMatch(p.get("chat-transcript").textContent,/RECOVERED_CANARY/);
     }
   }
 }
})().catch(error=>{process.stderr.write(error.stack);process.exitCode=1;});
"""
        result = subprocess.run(
            ["node", "-e", driver, str(Path(__file__).resolve().parents[1] / "ui/app.js")],
            text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_professor_signoff_requires_exact_explicit_selection_and_current_memory(self):
        driver = _DRIVER.split('(async()=>{')[0] + r"""
(async()=>{
  const assert = require('node:assert/strict');
  const p = await boot();
  p.run('var section=document.createElement("section"), field=document.createElement("textarea"), active=true;');
  p.run('field.value="May I ask about class?"; var signoff=offerProfessorSignoff(section,field,()=>active,value=>field.value=value);');
  const [inspect, preview, apply, resolve] = p.run('section.children');
  const request = 'professor-email-signoff';
  const record = {
    status:'professor-signoff', text:'Best, Alex',
    id:'00000000-0000-4000-8000-000000000001',
    store_epoch:'00000000-0000-4000-8000-000000000002'
  };
  const count = () => p.calls.filter(call=>call.cmd===request).length;
  const body = () => p.run('field.value');
  const original = body();
  p.handlers[request] = () => record;
  assert.equal(count(), 0);
  await inspect.listeners.click();
  assert.equal(body(), original);
  assert.match(preview.textContent, /Best, Alex/);
  assert.equal(apply.hidden, false);
  const delayed = deferred();
  p.handlers[request] = () => delayed.promise;
  const applying = apply.listeners.click();
  p.run('field.value="Keep this newer edit."');
  delayed.resolve(record);
  await applying;
  assert.equal(body(), 'Keep this newer edit.');
  p.handlers[request] = () => record;
  await apply.listeners.click();
  assert.equal(body(), 'Keep this newer edit.\n\nBest, Alex');
  assert.equal(await p.run('signoff.checkBeforeReview(field.value)'), true);
  p.handlers[request] = () => ({status:'rejected',reason:'local-memory-unavailable-or-outcome-unknown'});
  assert.equal(await p.run('signoff.checkBeforeReview(field.value)'), false);
  assert.equal(body(), 'Keep this newer edit.\n\nBest, Alex');
  assert.match(preview.textContent, /could not be verified/);
  p.handlers[request] = () => ({status:'professor-signoff-missing'});
  assert.equal(await p.run('signoff.checkBeforeReview(field.value)'), false);
  assert.equal(body(), 'Keep this newer edit.');
  p.handlers[request] = () => record;
  await inspect.listeners.click();
  p.handlers[request] = () => ({...record,store_epoch:'00000000-0000-4000-8000-000000000003'});
  await apply.listeners.click();
  assert.equal(body(), 'Keep this newer edit.');
  assert.equal(apply.hidden, true);
  assert.equal(count(), 8);
  p.handlers[request] = () => ({status:'professor-signoff-ambiguous'});
  const listRequest = 'professor-email-signoff-preferences';
  const memory = {
    status:'local-memory-list', profile:'local-user-statements-launch-v2',store_epoch:record.store_epoch,
    scope:'this-local-Imperium-state',authority:'caller-authored-context-only',world_truth:'not-verified',
    completion:'not-tracked',local_change:'none',target_id:null,retention:p.run('localMemoryRetention'),
    model_use:false,external_effects:[],
    records:[{id:record.id,kind:'preference',text:'Professor email sign-off: Best, Alex',selection_proof:'a'.repeat(64)}]
  };
  p.handlers[listRequest] = () => memory;
  await inspect.listeners.click();
  assert.equal(resolve.hidden,false);
  assert.equal(apply.hidden,true);
  assert.equal(p.calls.filter(call=>call.cmd===listRequest).length,0);
  await resolve.listeners.click();
  const transcript=p.get('chat-transcript');
  assert.match(transcript.textContent,/Saved professor email sign-offs.*Professor email sign-off: Best, Alex/);
  assert.equal(body(),'Keep this newer edit.');
  assert.equal(p.calls.filter(call=>call.cmd===listRequest).length,1);
  async function say(text) {
    p.get('chat-text').value=text;
    await p.run('sendChat({preventDefault(){}})');
  }
  await say('Review competing professor email sign offs.');
  assert.match(transcript.textContent,/Open an editable professor draft/);
  assert.equal(p.calls.filter(call=>call.cmd===listRequest).length,1);
  p.run('pendingProfessorWording={ticket:chatTicket,reviewCompetingSignoffs:signoff.reviewCompeting}');
  await say('Review competing sign offs.');
  assert.equal(p.calls.filter(call=>call.cmd===listRequest).length,2);
  const delayedList=deferred();
  p.handlers[listRequest]=()=>delayedList.promise;
  const pending=say('Review competing sign-offs');
  await flush();
  assert.equal(p.calls.filter(call=>call.cmd===listRequest).length,3);
  p.run('active=false');
  delayedList.resolve({...memory,records:[{...memory.records[0],text:'Professor email sign-off: STALE_CANARY'}]});
  await pending;
  assert.doesNotMatch(transcript.textContent,/STALE_CANARY/);
  assert.equal(p.run('chatBusy'),false);
  assert.ok(!p.calls.some(call=>call.cmd==='agent-chat'||call.cmd==='model-start'));
  p.run('active=true');
  p.handlers[request] = () => record;
  await inspect.listeners.click();
  assert.equal(resolve.hidden,true);
  await apply.listeners.click();
  assert.equal(body(),'Keep this newer edit.\n\nBest, Alex');
  for (const scenario of ['before','during','current']) {
    const sms=await boot();
    sms.run('var card=document.createElement("section"), smsBody=document.createElement("textarea"); smsBody.value="Original draft";');
    sms.run('var origin={inbound:"synthetic-receipt",body:"Original SMS"}; pendingProfessorWording={ticket:chatTicket,smsOrigin:origin,revokeSMS(){smsBody.value="";}}; var view=pendingProfessorWording; offerProfessorSignoff(card,smsBody,()=>pendingProfessorWording===view,value=>smsBody.value=value,origin);');
    sms.handlers[request]=()=>({status:'professor-signoff-ambiguous'});
    let stopped=false;
    const receipt='texting-request-draft';
    sms.handlers[receipt]=()=>stopped ? {status:'texting-disabled'} :
      {status:'texting-chat-draft',inbound:'synthetic-receipt',body:'Original SMS'};
    sms.handlers[listRequest]=()=>{
      if(scenario==='during') stopped=true;
      return memory;
    };
    const [inspectSMS,,,reviewSMS]=sms.run('card.children');
    await inspectSMS.listeners.click();
    sms.calls.length=0;
    stopped=scenario==='before';
    await reviewSMS.listeners.click();
    const commands=sms.calls.map(call=>call.cmd).filter(cmd=>[receipt,listRequest].includes(cmd));
    assert.deepEqual(commands,scenario==='before' ? [receipt] : [receipt,listRequest,receipt]);
    const chat=sms.get('chat-transcript').textContent;
    if(scenario==='current'){
      assert.match(chat,/Saved professor email sign-offs/);
      assert.equal(sms.run('smsBody.value'),'Original draft');
    }else{
      assert.doesNotMatch(chat,/Best, Alex/);
      assert.equal(sms.run('smsBody.value'),'');
    }
    assert.equal(sms.run('chatBusy'),false);
  }
  for (const action of ['reviewSaved','addReviewed','correctReviewed']) {
    for (const timing of ['before','during']) {
      const sms=await boot();
      sms.run('var card=document.createElement("section"), field=document.createElement("textarea"); field.value="Original"; var origin={inbound:"r",body:"SMS"}; var view={ticket:chatTicket,smsOrigin:origin,revokeSMS(){field.value="";card.children[1].textContent="";}}; pendingProfessorWording=view; var controls=offerProfessorSignoff(card,field,()=>pendingProfessorWording===view,value=>field.value=value,origin);');
      const receipt='texting-request-draft', correction='professor-email-signoff-correct';
      let stopped=false;
      sms.handlers[receipt]=()=>stopped ? {status:'texting-disabled'} : {status:'texting-chat-draft',inbound:'r',body:'SMS'};
      sms.handlers[request]=()=>record;
      if(action!=='reviewSaved') await sms.run('controls.reviewSaved()');
      sms.calls.length=0;
      stopped=timing==='before';
      const operation=action==='correctReviewed' ? correction : request;
      sms.handlers[operation]=()=>{
        stopped=true;
        return action==='correctReviewed' ? {status:'professor-signoff-replaced',text:'New wording'} : record;
      };
      await sms.run('controls.'+action+'("New wording")');
      assert.deepEqual(sms.calls.map(call=>call.cmd),timing==='before' ? [receipt] : [receipt,operation,receipt]);
      assert.equal(sms.run('field.value'),'');
      assert.doesNotMatch(sms.run('card.textContent'),/Best, Alex|Saved the replacement/);
      assert.equal(sms.run('chatBusy'),false);
    }
  }
})().catch(error=>{process.stderr.write(String(error.stack));process.exitCode=1;});
"""
        result = subprocess.run(
            ['node', '-e', driver, str(Path(__file__).resolve().parents[1] / 'ui' / 'app.js')],
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_account_access_in_chat_reports_configuration_without_requesting_access(self):
        script = Path(__file__).resolve().parents[1]/'ui/app.js'
        driver = _DRIVER.split('(async()=>{')[0] + r"""
(async()=>{
 const outcomes={};
 for(const mode of ["web","empty","gmail-only","all"]){
  const native=[];
  const bridge=mode==="web"?null:{messageHandlers:{canvasAssignment:{postMessage:q=>{native.push(q);return null;}}}};
  const flags=mode==="gmail-only"?"gmail":mode==="empty"?"":"canvas gmail gmail-inbox google-calendar";
  const p=await boot(bridge,flags);
  const transcript=p.get("chat-transcript"), walk=n=>[n,...n.children.flatMap(walk)];
  await p.get("skip-account-setup").listeners.click();
  p.get("chat-text").value="What accounts can you access?";
  await p.run("sendChat({preventDefault(){}})");
  const open=walk(transcript).find(n=>n.listeners.click && n.textContent==="Open account setup");
  if(open)await open.listeners.click();
  const after=p.get("account-setup").hidden;
  if(open){await p.get("skip-account-setup").listeners.click();await p.run("clearChat()");await open.listeners.click();}
  outcomes[mode]={native, calls:p.calls.map(c=>c.cmd), text:open?open.parent.textContent:transcript.textContent,
   opened:!after, staleClosed:p.get("account-setup").hidden};
 }
 process.stdout.write(JSON.stringify(outcomes));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
"""
        ran = subprocess.run(['node','-e',driver,str(script)],capture_output=True,text=True,timeout=10)
        self.assertEqual(ran.returncode,0,ran.stderr)
        for mode, row in json.loads(ran.stdout).items():
            with self.subTest(mode=mode):
                self.assertEqual(row['opened'],mode in ('gmail-only','all'))
                self.assertTrue(row['staleClosed'])
                self.assertEqual(row['native'],[dict(cancel=True)] if mode in ('gmail-only','all') else [])
                self.assertTrue(set(row['calls']) <= {'model-status','chat-clear'})
                self.assertEqual(row['text'].count('Available to connect'),{'web':0,'empty':0,'gmail-only':1,'all':4}[mode])
                self.assertIn('Account access',row['text'])

    def test_account_access_checks_only_the_selected_status_and_drops_late_reply(self):
        script = Path(__file__).resolve().parents[1]/'ui/app.js'
        driver = _DRIVER.split('(async()=>{')[0] + r"""
(async()=>{
 const requests=[], held=deferred();
 const bridge={messageHandlers:{canvasAssignment:{postMessage:q=>{
  requests.push(q);
  if(q.calendar_action)return held.promise;
  const profile=q.inbox_action?"inbox-connection-status-v1":"canvas-connection-message-v1";
  return {profile,...(q.inbox_action?{phase:"connected"}:{}),message:q.canvas_action?"CANVAS_STATUS":q.gmail_action?"SENDER_STATUS":"INBOX_STATUS"};
 }}}};
 const page=await boot(bridge,"canvas gmail gmail-inbox google-calendar"), transcript=page.get("chat-transcript");
 const walk=n=>[n,...n.children.flatMap(walk)];
 const click=name=>walk(transcript).find(n=>n.listeners.click && n.textContent===name).listeners.click();
 page.get("chat-text").value="Show account access";
 await page.run("sendChat({preventDefault(){}})");
 const before=requests.slice();
 await click("Check Canvas status");
 await click("Check Gmail sending status");
 await click("Check Gmail inbox status");
 page.get("chat-text").value="Canvas status";await page.run("sendChat({preventDefault(){}})");
 const shown=transcript.textContent;
 const pending=click("Check Google Calendar status");
 await flush();
 await page.run("clearChat()");
 held.resolve({profile:"calendar-connection-status-v1",phase:"connected",message:"LATE_CALENDAR_STATUS"});
 await pending;
 process.stdout.write(JSON.stringify({requests,before,shown,after:transcript.textContent,calls:page.calls.map(q=>q.cmd)}));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
"""
        ran = subprocess.run(['node','-e',driver,str(script)],capture_output=True,text=True,timeout=10)
        self.assertEqual(ran.returncode,0,ran.stderr)
        row=json.loads(ran.stdout)
        self.assertEqual(row['before'],[])
        self.assertEqual(row['requests'],[dict(canvas_action='status'),dict(gmail_action='status'),
                                          dict(inbox_action='status'),dict(canvas_action='status'),dict(calendar_action='status'),dict(cancel=True)])
        self.assertEqual(row['calls'],['model-status','chat-clear'])
        for value in ('CANVAS_STATUS','SENDER_STATUS','INBOX_STATUS'):
            self.assertIn(value,row['shown'])
        self.assertEqual(row['shown'].count('Checked at'),3)
        self.assertNotIn('LATE_CALENDAR_STATUS',row['after'])

    def test_calendar_briefing_displays_only_current_snapshot_without_sending_it_to_planner(self):
        script = Path(__file__).resolve().parents[1]/'ui/app.js'
        driver = _DRIVER.split('(async()=>{')[0] + r"""
(async()=>{
 const outcomes={};
 for(const mode of ["typed","button","missing","expired","retired","status","unverified"]){
  const native=[], held=deferred();
  const bridge={messageHandlers:{canvasAssignment:{postMessage:q=>{
   native.push(q);
   if(q.calendar_action==="status")return {profile:"calendar-connection-status-v1",phase:"connected",message:"Status"};
   if(q.cancel)return null;
   return {profile:"calendar-primary-window-v1",calendar_zone:"UTC",usable_complete:false,account_label:"synthetic",
    candidates:[{title:"CALENDAR_FIXTURE",timing:{kind:"instant",start:"2030-01-01T14:00:00Z",end:"2030-01-01T15:00:00Z"},
      status:"confirmed",blocks_time:true}]};
  }}}};
  const p=await boot(bridge,"google-calendar");
  const transcript=p.get("chat-transcript"), walk=n=>[n,...n.children.flatMap(walk)];
  const submit=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
  if(mode!=="missing")await submit("Read Google Calendar");
  if(mode==="expired")p.run("Date=class extends Date{static now(){return new this().getTime()+360000;}}");
  if(mode==="status")await submit("Google Calendar status");
  const plan={status:"answered",tool:"day.reviewed",authority:"read-only-tools",reply:"REVIEWED_LOCAL_PLAN",
    effects:mode==="unverified"?["unexpected"]:[],data:{effects:[]}};
  p.handlers["reviewed-day-plan"]=()=>mode==="retired"?held.promise:plan;
  const pick=walk(transcript).find(n=>n.textContent==="Show beside my daily briefing" && n.listeners.click);
  const run=mode==="button"?pick.listeners.click():submit("Show my daily briefing with this Calendar");
  if(mode==="retired"){await flush();await p.run("clearChat()");held.resolve(plan);}
  await run;
  const briefing=transcript.children.find(n=>n.className==="chat-assistant" && n.textContent.startsWith("Daily briefing with"));
  outcomes[mode]={native,plans:p.calls.filter(q=>q.cmd==="reviewed-day-plan"),briefing:briefing?.textContent||""};
 }
 process.stdout.write(JSON.stringify(outcomes));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
"""
        ran = subprocess.run(['node','-e',driver,str(script)],capture_output=True,text=True,timeout=10)
        self.assertEqual(ran.returncode,0,ran.stderr)
        for mode, row in json.loads(ran.stdout).items():
            with self.subTest(mode=mode):
                expected = [] if mode == 'missing' else [dict(calendar_action='read')]
                if mode == 'retired':
                    expected.append(dict(cancel=True))
                if mode == 'status':
                    expected.append(dict(calendar_action='status'))
                self.assertEqual(row['native'],expected)
                self.assertEqual(row['plans'],[dict(cmd='reviewed-day-plan')] if mode in ('typed','button','retired','unverified') else [])
                if mode in ('typed','button'):
                    self.assertIn('REVIEWED_LOCAL_PLAN',row['briefing'])
                    self.assertIn('CALENDAR_FIXTURE',row['briefing'])
                    self.assertIn('Partial results',row['briefing'])
                else:
                    self.assertEqual(row['briefing'],'')

    def test_syllabus_file_followup_uses_native_review_and_discards_new_chat_reply(self):
        script = Path(__file__).resolve().parents[1]/'ui'/'app.js'
        driver = _DRIVER.split('(async()=>{')[0] + r'''
(async()=>{
 const requests=[], result=deferred(), syllabus=deferred();
 const bridge={messageHandlers:{canvasAssignment:{postMessage:async request=>{
   requests.push(request);
   if(request.course_clue)return {profile:"canvas-discover-courses-v1",origin:"https://school.example.test",
     course_clue:"ACCT",coverage_complete:false,matches:[{course_id:"82",code:"ACCT 1",name:"Accounting"}]};
   if(request.syllabus_course_id)return syllabus.promise;
   if(request.file_ticket)return result.promise;
   return null;
 }}}};
 const page=await boot(bridge,"canvas");
 await page.run('findProfessorFromCanvas("Email my ACCT professor",{clue:"ACCT",wording:""})');
 if(page.get("chat-activity").textContent!=="Choose a Canvas course to continue.")throw Error("Course choice status missing");
 const all=element=>[element,...element.children.flatMap(all)];
 let course=all(page.get("chat-transcript")).find(el=>el.textContent==="ACCT 1 · Accounting" && el.listeners.click);
 const reading=course.listeners.click();
 await flush();
 if(page.get("chat-activity").textContent!=="Checking the Canvas syllabus…")throw Error("Syllabus status missing");
 syllabus.resolve({profile:"canvas-discover-syllabus-v1",origin:"https://school.example.test",
   course_id:"82",contacts:[],resource_sha256:"a".repeat(64),file_references:["91"],file_ticket:"b".repeat(32)});
 await reading;
 const file=all(page.get("chat-transcript")).find(el=>el.textContent==="Review file 91");
 const pending=file.listeners.click();await flush();
 await page.run("clearChat()");
 result.resolve({profile:"canvas-syllabus-file-metadata-v1",origin:"https://school.example.test",course_id:"82",
   file_id:"91",display_name:"STALE_FILE_DETAILS",bytes_admitted:false,pdf_bytes_verified:false});
 await pending;
 process.stdout.write(JSON.stringify({requests,text:page.get("chat-transcript").textContent}));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
'''
        result = subprocess.run(['node','-e',driver,str(script)],capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)
        view = json.loads(result.stdout)
        self.assertEqual(view['requests'][:3], [
            dict(course_clue='ACCT'), dict(syllabus_course_id='82'),
            dict(file_ticket='b'*32,file_id='91')])
        self.assertNotIn('STALE_FILE_DETAILS',view['text'])

    def test_calendar_comparison_reads_only_local_plan_and_retires_stale_result(self):
        script=Path(__file__).resolve().parents[1]/'ui/app.js'
        driver=_DRIVER.split('(async()=>{')[0]+r"""
(async()=>{
 const output={};
 for (const mode of ["current","typed","expired","retired","untrusted","nested-effect","proposal-effect","empty-plan","no-snapshot","approve","nested-exclusion-effect","decline","stale-review","reselect","wrong-echo","fraction","status-retires","stale-reply","out-of-horizon","typed-exclusion","typed-cancel","typed-unknown","typed-replaces-with-unknown","typed-no-review","typed-expired"]){
  const requests=[],held=deferred();
  const event=(title,blocks_time,start,end)=>({title,blocks_time,status:"confirmed",timing:{kind:"instant",start,end}});
  const snapshot={profile:"calendar-primary-window-v1",calendar_zone:"UTC",account_label:"fixture@example.test",
    start:"2030-01-01T00:00:00Z",end:"2030-01-02T00:00:00Z",usable_complete:false,candidates:[
      event("BLOCKING",true,mode==="fraction"?"2030-01-01T13:00:00.000001Z":"2030-01-01T13:00:00Z","2030-01-01T14:00:00Z"),
      event("TRANSPARENT",false,"2030-01-01T13:00:00Z","2030-01-01T14:00:00Z"),
      event("TOUCHES_END",true,"2030-01-01T13:45:00Z","2030-01-01T15:00:00Z")]};
  const horizon=mode==="out-of-horizon"?{start:"2030-01-01T13:15:00Z",end:"2030-01-02T13:15:00Z"}:
    {start:"2030-01-01T00:00:00Z",end:"2030-01-02T00:00:00Z"};
  const plan={status:"answered",tool:"day.reviewed",authority:"read-only-tools",
    history_scope:"explicit host plan; no model or history mutation",effects:mode==="untrusted"?["write"]:[],
    data:mode==="empty-plan"?{coverage:"no reviewed rows selected",effects:[]}:{planning_window:horizon,effects:mode==="nested-effect"?["synthetic effect"]:[],proposal:{authority:"proposal-only",
      effects:mode==="proposal-effect"?["synthetic effect"]:[],
      blocks:[{id:"only-reviewed",title:"REVIEWED_WORK",kind:"work",start:"2030-01-01T13:30:00Z",end:"2030-01-01T13:45:00Z"}]}}};
  const p=await boot({messageHandlers:{canvasAssignment:{postMessage:async request=>{requests.push(request);return snapshot;}}}},
    "google-calendar");
  p.handlers["reviewed-calendar-comparison"]=()=>mode==="retired"?held.promise:plan;
  if (mode!=="no-snapshot") {
    p.get("chat-text").value="What is on my Google Calendar";await p.run("sendChat({preventDefault(){}})");
  }
  const transcript=p.get("chat-transcript"), walk=n=>[n,...n.children.flatMap(walk)];
  const compare=walk(transcript).find(n=>n.listeners.click && n.textContent==="Compare with my reviewed plan");
  if(mode==="expired")p.run('Date=class extends Date{static now(){return new this().getTime()+360000;}}');
  const before=p.calls.filter(x=>x.cmd==="reviewed-calendar-comparison").length;
  let pending;
  if(mode==="typed" || mode==="no-snapshot"){
    p.get("chat-text").value="Compare my calendar with my plan";pending=p.run("sendChat({preventDefault(){}})");
  }else pending=compare.listeners.click();
  if(mode==="retired"){await flush();await p.run("clearChat()");held.resolve(plan);}
  await pending;
  const result=walk(transcript).find(n=>n.textContent.startsWith("Calendar and reviewed plan · possible overlaps") && n.children.length);
  const find=t=>walk(transcript).find(n=>n.listeners.click && n.textContent.startsWith(t));
  const option=find("Review exclusion:");
  const window={start:"2030-01-01T13:00:00Z",end:"2030-01-01T14:00:00Z"};
  const response={...plan,reply:"EXCLUDED_WORK",data:{work_exclusion:window,planning_window:horizon,
    effects:mode==="nested-exclusion-effect"?["synthetic effect"]:[],
    proposal:{authority:"proposal-only",effects:[],work_exclusion:mode==="wrong-echo"?{...window,end:"2030-01-01T14:01:00Z"}:window,blocks:[]}}};
  const exclusionReply=deferred();
  p.handlers["reviewed-day-exclusion"]=()=>mode==="stale-reply"?exclusionReply.promise:response;
  if(["approve","nested-exclusion-effect","decline","stale-review","reselect","wrong-echo","status-retires","stale-reply"].includes(mode)){
    await option.listeners.click();
    const apply=find("Apply to one proposal");
    if(mode==="decline")await find("Cancel exclusion").listeners.click();
    if(mode==="stale-review")await p.run("clearChat()");
    if(mode==="reselect")await option.listeners.click();
    if(mode==="status-retires")await p.run('googleCalendarFromChat("status")');
    const applying=apply.listeners.click();
    if(mode==="stale-reply"){await flush();await p.run("clearChat()");exclusionReply.resolve(response);}
    await applying;await apply.listeners.click();
  }
  if(mode.startsWith("typed-")){
    const type=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
    if(mode!=="typed-no-review")await type(mode==="typed-unknown"?"Review Calendar overlap 11":"Review Calendar overlap one.");
    if(mode==="typed-replaces-with-unknown")await type("Review Calendar overlap eleven");
    if(mode==="typed-cancel")await type("Cancel this Calendar exclusion");
    if(mode==="typed-expired")p.run('Date=class extends Date{static now(){return new this().getTime()+360000;}}');
    await type("Apply this Calendar exclusion");
    await type("Apply this Calendar exclusion");
  }
  output[mode]={option:!!option,exclusions:p.calls.filter(x=>x.cmd==="reviewed-day-exclusion"),requests,before,planCalls:p.calls.filter(x=>x.cmd==="reviewed-calendar-comparison"),
    result:result?.textContent||"",text:transcript.textContent};
 }
 process.stdout.write(JSON.stringify(output));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
"""
        ran=subprocess.run(['node','-e',driver,str(script)],capture_output=True,text=True,timeout=10)
        self.assertEqual(ran.returncode,0,ran.stderr)
        for mode,value in json.loads(ran.stdout).items():
            with self.subTest(mode=mode):
                expected=[] if mode=='no-snapshot' else [dict(calendar_action='read')]
                if mode in ('retired','stale-review','stale-reply'):
                    expected.append(dict(cancel=True))
                if mode=='status-retires':
                    expected.append(dict(calendar_action='status'))
                self.assertEqual(value['requests'],expected)
                self.assertEqual(value['before'],0)
                self.assertEqual(value['planCalls'],[] if mode in ('expired','no-snapshot') else [dict(cmd='reviewed-calendar-comparison')])
                self.assertEqual(value['exclusions'],[dict(cmd='reviewed-day-exclusion',start='2030-01-01T13:00:00Z',
                    end='2030-01-01T14:00:00Z',human_confirmed=True)] if mode in ('approve','nested-exclusion-effect','wrong-echo','stale-reply','typed-exclusion') else [])
                self.assertEqual('EXCLUDED_WORK' in value['text'],mode in ('approve','typed-exclusion'))
                if mode in ('typed-cancel','typed-unknown','typed-replaces-with-unknown','typed-no-review'):
                    self.assertIn('Review a current Calendar overlap',value['text'])
                if mode=='typed-expired':
                    self.assertIn('Read Google Calendar again before applying',value['text'])
                if mode in ('fraction','out-of-horizon'):
                    self.assertFalse(value['option'])
                if mode.startswith('typed-') or mode in ('current','typed','approve','nested-exclusion-effect','decline','stale-review','reselect','wrong-echo','fraction','status-retires','stale-reply','out-of-horizon'):
                    self.assertIn('Calendar: BLOCKING',value['result'])
                    self.assertIn('Proposed work: REVIEWED_WORK',value['result'])
                    self.assertIn('Calendar coverage is partial',value['result'])
                    if mode not in ('fraction','out-of-horizon'):
                        self.assertIn('Review option 1',value['result'])
                    else:
                        self.assertNotIn('Review option',value['result'])
                    self.assertNotIn('TRANSPARENT',value['result'])
                    self.assertNotIn('TOUCHES_END',value['result'])
                elif mode=='empty-plan':
                    self.assertIn('No reviewed plan block falls within',value['result'])
                else:
                    self.assertEqual(value['result'],'')
                    if mode=='no-snapshot':
                        self.assertIn('Read a Google Calendar window first',value['text'])

    def test_selected_google_calendar_day_has_exact_request_and_rejects_foreign_day(self):
        script = Path(__file__).resolve().parents[1]/'ui'/'app.js'
        driver = _DRIVER.split('(async()=>{')[0].replace(
            " setAttribute(){}", " focus(){this.focused=true;}\n setAttribute(){}",
        ) + r"""
(async()=>{
 const data={};
 for(const mode of ["typed","form","empty","invalid","other-day","retired","closed-setup","changed-date","unconfigured"]){
  const calls=[],held=deferred(),day="2030-03-10";
  const fixture={profile:"calendar-primary-window-v1",requested_day:mode==="other-day"?"2030-03-11":day,
     day_zone:"America/Chicago",calendar_zone:"UTC",account_label:"calendar@example.test",usable_complete:false,
     candidates:[{title:"DATE_FIXTURE",timing:{kind:"instant",start:"2030-03-10T13:00:00Z",end:"2030-03-10T14:00:00Z"},
       status:"confirmed",blocks_time:true}]};
  const p=await boot({messageHandlers:{canvasAssignment:{postMessage:async request=>{
     calls.push(request);return ["retired","closed-setup","changed-date"].includes(mode) && request.calendar_action?held.promise:fixture;
  }}}},mode==="unconfigured"?"gmail-inbox":"google-calendar");
  let action;
  if(["form","empty","invalid","closed-setup","changed-date"].includes(mode)){
    p.get("calendar-day").value=mode==="empty"?"":mode==="invalid"?"2030-02-30":day;
    action=p.get("calendar-read-day").listeners.click();
  }else{
    p.get("chat-text").value="What’s on my Google Calendar on "+day+"?";
    action=p.run("sendChat({preventDefault(){}})");
  }
  if(mode==="retired"){await flush();await p.run("clearChat()");held.resolve(fixture);}
  if(mode==="closed-setup"){
    await flush();
    await p.get("skip-account-setup").listeners.click();
    await p.get("open-account-setup").listeners.click();
    held.resolve(fixture);
  }
  if(mode==="changed-date"){await flush();p.get("calendar-day").value="2030-03-11";held.resolve(fixture);}
  await action;
  if(p.run("chatBusy"))throw new Error("Calendar action left chat busy");

  const handoff=p.get("setup-calendar-plan"), offered=handoff.hidden===false;
  if(mode==="form"){
    await handoff.listeners.click();
    if(!p.get("account-setup").hidden || !handoff.hidden)throw new Error("Setup did not close");
    const transcript=p.get("chat-transcript"), walk=node=>[node,...node.children.flatMap(walk)];
    const compare=walk(transcript).find(node=>node.textContent==="Compare with my reviewed plan"&&node.focused);
    if(!compare)throw new Error("Calendar comparison did not receive focus");
    await compare.listeners.click();
    if(!p.calls.some(call=>call.cmd==="reviewed-plan-on-date" && call.day===day))throw new Error("The focused comparison could not start");
    const sent=p.calls.length;
    await p.get("open-account-setup").listeners.click();
    await p.get("skip-account-setup").listeners.click();
    await compare.listeners.click();
    if(p.calls.length!==sent)throw new Error("Comparison survived a later setup visit");
  }
  data[mode]={offered,calls,text:p.get("chat-transcript").textContent,
              feedback:p.get("setup-calendar-feedback").textContent,commands:p.calls.map(x=>x.cmd)};
 }
 process.stdout.write(JSON.stringify(data));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
"""
        ran = subprocess.run(['node','-e',driver,str(script)],capture_output=True,text=True,timeout=10)
        self.assertEqual(ran.returncode,0,ran.stderr)
        for mode,result in json.loads(ran.stdout).items():
            with self.subTest(mode=mode):
                expected=[] if mode in ('empty','invalid','unconfigured') else [dict(calendar_action='read-day',day='2030-03-10')]
                if mode=='retired':
                    expected.append(dict(cancel=True))
                self.assertEqual(result['calls'],expected)
                self.assertNotIn('agent-chat',result['commands'])
                self.assertEqual(result['offered'], mode == 'form')
                current=mode in ('typed','form')
                self.assertEqual('DATE_FIXTURE' in result['text'],current)
                self.assertEqual('Account calendar@example.test.' in result['text'],current)
                self.assertEqual('Date selected in America/Chicago. Event times shown in UTC.' in result['text'],current)
                if mode in ('empty','invalid'):
                    self.assertIn('Choose a valid date first',result['feedback'])
                if mode in ('closed-setup','changed-date'):
                    self.assertNotIn('calendar@example.test',result['feedback'])

    def test_one_label_preview_is_explicit_and_never_falls_back_to_inbox(self):
        script = Path(__file__).resolve().parents[1]/'ui/app.js'
        driver = _DRIVER.split('(async()=>{')[0].replace(
            " setAttribute(){}", " focus(){this.focused=true;}\n setAttribute(){}",
        ) + r'''
(async()=>{
 const report={};
 for(const mode of ["typed","button","mismatch","retired","closed-setup","not-configured"]){
  const calls=[],wait=deferred();
  const payload={profile:"gmail-label-header-preview-v1",account_label:"reader@example.test",
    label_name:"Project reading",usable_complete:false,
    rows:[{subject_header:"LABEL_SUBJECT",from_header:null,internal_date:"2030-01-01T00:00:00+00:00"}]};
  const bridge={messageHandlers:{canvasAssignment:{postMessage:async request=>{
    calls.push(request);
    if(request.inbox_action==="read-label")return ["retired","closed-setup"].includes(mode)?wait.promise:
      mode==="mismatch"?{...payload,profile:"gmail-inbox-header-preview-v1"}:payload;
    return null;
  }}}};
  const p=await boot(bridge,mode==="not-configured"?"gmail":"gmail-inbox"),initial=calls.length;
  let action;
  if(mode==="button" || mode==="closed-setup")action=p.get("inbox-read-label").listeners.click();
  else {
    p.get("chat-text").value="Preview one Gmail label";
    action=p.run("sendChat({preventDefault(){}})");
  }
  if(mode==="retired"){await flush();await p.run("clearChat()");wait.resolve(payload);}
  if(mode==="closed-setup"){
    await flush();
    await p.get("skip-account-setup").listeners.click();
    await p.get("open-account-setup").listeners.click();
    wait.resolve(payload);
  }
  await action;
  if(mode==="closed-setup" && (p.run("activeGmailHeaderPreview") || p.run("chatBusy") ||
     p.get("setup-inbox-feedback").textContent)) throw new Error("Closed setup published a stale inbox preview");
  const handoff=p.get("setup-inbox-preview"), offered=handoff.hidden===false;
  if(mode==="button"){
    await handoff.listeners.click();
    const transcript=p.get("chat-transcript");
    if(!p.get("account-setup").hidden || !handoff.hidden ||
       !transcript.children.some(node=>node.focused && node.textContent.includes("LABEL_SUBJECT")))
      throw new Error("Preview was not focused in chat");
    p.get("chat-text").value="Find in Gmail preview: LABEL_SUBJECT";
    await p.run("sendChat({preventDefault(){}})");
    if(!transcript.textContent.includes("Matching Gmail headers"))throw new Error("Local filter did not run");
    p.handlers["reviewed-day-plan"]=()=>({status:"answered",tool:"day.reviewed",authority:"read-only-tools",
      reply:"Reviewed local work",effects:[],data:{effects:[]}});
    const walk=node=>[node,...node.children.flatMap(walk)];
    const planning=walk(transcript).find(node=>node.textContent==="Show my reviewed plan");
    await planning.listeners.click();
    if(!transcript.textContent.includes("Reviewed local work"))throw new Error("Plan did not render");
    const planningCalls=p.calls.filter(q=>q.cmd==="reviewed-day-plan");
    if(JSON.stringify(planningCalls)!==JSON.stringify([{cmd:"reviewed-day-plan"}]))
      throw new Error("Plan request carried preview data");
  }
  report[mode]={offered,calls,initial,text:p.get("chat-transcript").textContent,cmds:p.calls.map(c=>c.cmd)};
 }
 process.stdout.write(JSON.stringify(report));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
'''
        ran=subprocess.run(['node','-e',driver,str(script)],capture_output=True,text=True,timeout=10)
        self.assertEqual(ran.returncode,0,ran.stderr)
        for mode,result in json.loads(ran.stdout).items():
            with self.subTest(mode=mode):
                self.assertEqual(result['initial'],0)
                self.assertEqual(result['offered'], mode == 'button')
                expected=[] if mode=='not-configured' else [dict(inbox_action='read-label')]
                if mode=='retired':
                    expected.append(dict(cancel=True))
                self.assertEqual(result['calls'],expected)
                self.assertNotIn('agent-chat',result['cmds'])
                self.assertEqual('LABEL_SUBJECT' in result['text'],mode in ('typed','button'))
                self.assertEqual('Partial preview of the selected label' in result['text'],mode in ('typed','button'))

    def test_inbox_preview_does_not_use_sender_route_or_survive_new_chat(self):
        script = Path(__file__).resolve().parents[1]/'ui'/'app.js'
        driver = _DRIVER.split('(async()=>{')[0] + r'''
(async()=>{
 const requests=[], reading=deferred();
 const bridge={messageHandlers:{canvasAssignment:{postMessage:async request=>{
   requests.push(request);
   if(request.inbox_action==="read") return reading.promise;
   return {profile:"inbox-connection-status-v1",phase:"connected",message:"Fixture connection"};
 }}}};
 const page=await boot(bridge,"gmail-inbox"),sender=await boot(bridge,"gmail");
 await page.get("inbox-connect").listeners.click();
 page.get("chat-text").value="Preview my Gmail inbox";
 const pending=page.run("sendChat({preventDefault(){}})");
 await flush();
 await page.run("clearChat()");
 reading.resolve({profile:"gmail-inbox-header-preview-v1",account_label:"reader@example.test",
   rows:[{subject_header:"STALE_HEADER",from_header:null,internal_date:"2030-01-01T00:00:00+00:00"}]});
 await pending;
 process.stdout.write(JSON.stringify({requests,text:page.get("chat-transcript").textContent,
   hidden:sender.get("setup-gmail-inbox").hidden,senderHidden:page.get("setup-gmail-controls").hidden}));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
'''
        result = subprocess.run(['node', '-e', driver, str(script)], capture_output=True, check=True, timeout=10)
        view = json.loads(result.stdout)
        self.assertEqual(view['requests'], [{'inbox_action': 'connect'}, {'inbox_action': 'read'}, {'cancel': True}])
        self.assertNotIn('STALE_HEADER', view['text'])
        self.assertTrue(view['hidden'])
        self.assertTrue(view['senderHidden'])

    def test_calendar_controls_and_planning_stay_in_the_current_snapshot(self):
        script = Path(__file__).resolve().parents[1]/'ui'/'app.js'
        driver = _DRIVER.split('(async()=>{')[0] + r'''
(async()=>{
 const requests=[];
 const start=Date.now()+60*60*1000;
 const date=ms=>new Date(ms).toISOString();
 let complete=true;
 const bridge={messageHandlers:{canvasAssignment:{postMessage:async request=>{
  requests.push(request);
  if(request.calendar_action!=="read") return {profile:"canvas-connection-message-v1",message:"Synthetic review."};
  return {profile:"calendar-primary-window-v1", calendar_zone:"UTC", start:date(start),
   end:date(start+2*60*60*1000),usable_complete:complete,
   candidates:[{title:"Office hours",status:"confirmed",blocks_time:true,
    timing:{kind:"instant",start:date(start),end:date(start+35*60*1000)}}]};
 }}}};
 const page=await boot(bridge,"google-calendar"),plain=await boot(bridge,"gmail");
 const initial=requests.slice();
 await page.get("calendar-connect").listeners.click();
 await page.get("calendar-read").listeners.click();
 const transcript=page.get("chat-transcript");
 const findButton=entry=>entry.children.find(child=>child.textContent==="Suggest a 30-minute window");
 const first=findButton(transcript.children.at(-1));
 first.listeners.click();
 const planned=transcript.textContent;
 await page.get("calendar-disconnect").listeners.click();
 first.listeners.click();
 const stale=transcript.textContent;
 complete=false;
 await page.get("calendar-read").listeners.click();
 const partial=!findButton(transcript.children.at(-1));
 await plain.get("calendar-read").listeners.click();
 process.stdout.write(JSON.stringify({initial,requests,planned,stale,partial,
   hidden:plain.get("setup-google-calendar").hidden}));
})().catch(e=>{console.error(e);process.exitCode=1;});
'''
        result = subprocess.run(['node','-e',driver,str(script)],capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)
        value = json.loads(result.stdout)
        self.assertEqual(value['initial'], [])
        self.assertEqual(value['requests'], [{'calendar_action': action}
            for action in ('connect', 'read', 'disconnect', 'read')])
        self.assertIn('Calendar planning suggestion', value['planned'])
        self.assertIn('from this primary calendar only', value['planned'])
        self.assertIn('Read Google Calendar again', value['stale'])
        self.assertTrue(value['partial'])
        self.assertTrue(value['hidden'])

    def test_reader_return_checks_local_status_once_after_explicit_connect(self):
        script = Path(__file__).resolve().parents[1]/'ui'/'app.js'
        base = _DRIVER.split('(async()=>{')[0].replace(
            'window:{addEventListener(){},dispatchEvent(){}}',
            'window:{addEventListener(event, fn){if(event==="focus")this.focusCallback=fn;},dispatchEvent(){}}')
        driver = base + r'''
(async()=>{
 const requests=[];
 const calendar=process.argv[2]==="calendar";
 const key=calendar?"calendar_action":"inbox_action";
 const bridge={messageHandlers:{canvasAssignment:{postMessage:async request=>{
  requests.push(request[key]);
  const connected=request[key]==="status";
  return {profile:calendar?"calendar-connection-status-v1":"inbox-connection-status-v1",phase:connected?"connected":"awaiting-consent",
   message:connected?"Reader is connected.":"Finish in the browser."};
 }}}};
 const page=await boot(bridge,calendar?"google-calendar":"gmail-inbox");
 page.run("window.focusCallback()");await flush();
 const initial=requests.slice();
 await page.get(calendar?"calendar-connect":"inbox-connect").listeners.click();
 page.run("window.focusCallback()");await flush();
 page.run("window.focusCallback()");await flush();
 process.stdout.write(JSON.stringify({initial,requests,message:page.get("setup-account-status").textContent}));
})().catch(e=>{console.error(e);process.exitCode=1;});
'''
        for reader in ('calendar', 'inbox'):
            with self.subTest(reader=reader):
                result = subprocess.run(['node', '-e', driver, str(script), reader],
                                        capture_output=True, text=True, timeout=10)
                self.assertEqual(result.returncode, 0, result.stderr)
                observed = json.loads(result.stdout)
                self.assertEqual(observed['initial'], [])
                self.assertEqual(observed['requests'], ['connect', 'status'])
                self.assertTrue(observed['message'].startswith('Reader is connected. Choose '))

    def test_saved_gmail_controls_require_owned_capability_and_explicit_click(self):
        script = Path(__file__).resolve().parents[1]/'ui'/'app.js'
        driver = _DRIVER.split('(async()=>{')[0] + r'''
(async()=>{
 const calls=[];
 const native={messageHandlers:{canvasAssignment:{postMessage:async body=>{
  calls.push(body);return {profile:"canvas-connection-message-v1",message:"Native review ended."};
 }}}};
 const live=await boot(native,"gmail gmail-saved"),plain=await boot(native,"gmail"),web=await boot();
 const save=live.get("setup-gmail-save"),saved=live.get("setup-gmail-saved");
 const initial=calls.slice();
 await save.listeners.click();await saved.listeners.click();
 await plain.get("setup-gmail-save").listeners.click();
 process.stdout.write(JSON.stringify({initial,calls,visible:!save.hidden&&!saved.hidden,
  plainHidden:plain.get("setup-gmail-save").hidden,webHidden:web.get("account-setup").hidden}));
})().catch(e=>{console.error(e);process.exitCode=1;});
'''
        result = subprocess.run(['node','-e',driver,str(script)],capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(json.loads(result.stdout), dict(initial=[], calls=[{'gmail_action':'save'}, {'gmail_action':'saved'}],
                         visible=True, plainHidden=True, webHidden=True))

    def test_send_start_clear_stop_and_late_result_admission(self):
        script=Path(__file__).resolve().parents[1]/'ui'/'app.js'
        result=subprocess.run(['node','-e',_DRIVER,str(script)],capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertTrue(result.stdout,'Node driver must settle all awaited scenarios')
        value=json.loads(result.stdout)
        self.assertEqual(value['invalid'],['model-status'])
        self.assertNotIn('agent-chat',value['clear']['commands'])
        self.assertEqual(value['clear']['state'],'ready')
        self.assertFalse(value['clear']['busy'])
        self.assertNotIn('Discard this pending message',value['clear']['text'])
        self.assertNotIn('agent-chat',value['stop']['commands'])
        self.assertEqual(value['stop']['state'],'stopped')
        self.assertFalse(value['stop']['busy'])
        self.assertEqual(value['normal']['commands'],['model-status','model-start','agent-chat'])
        self.assertIn('Actual fixture reply',value['normal']['text'])
        self.assertFalse(value['normal']['busy'])
        self.assertNotIn('STALE_SENTINEL',value['late'])
        self.assertNotIn('agent-chat',value['loading']['commands'])
        self.assertFalse(value['loading']['busy'])

    def test_sms_onboarding_appears_only_for_configured_native_setup(self):
        script = Path(__file__).resolve().parents[1] / "ui/app.js"
        driver = _DRIVER.split("(async()=>{")[0] + r"""
(async()=>{
 const calls=[], held=deferred();
 const bridge={messageHandlers:{canvasAssignment:{postMessage:q=>{calls.push(q);return held.promise;}}}};
 const cases={};
 for(const [name,handler,flags] of [["plain",null,"sms"],["disabled",bridge,""],["configured",bridge,"sms"]]){
  const p=await boot(handler,flags);
  cases[name]={hidden:p.get("setup-sms-group").hidden,callsBefore:calls.length,feedback:""};
  const action=p.get("setup-sms").listeners.click;
  if(!action)continue;
  const first=action();
  await flush();
  await p.get("skip-account-setup").listeners.click();
  await p.get("open-account-setup").listeners.click();
  held.resolve({status:"texting-enabled",message:"SYNTHETIC SECRET MUST STAY NATIVE"});
  await first;
  cases[name].stale=p.get("setup-sms-feedback").textContent;
  await action();
  cases[name].feedback=p.get("setup-sms-feedback").textContent;
 }
 process.stdout.write(JSON.stringify({cases,calls}));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
"""
        result = subprocess.run(["node", "-e", driver, str(script)], text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        observed = json.loads(result.stdout)
        self.assertTrue(observed["cases"]["plain"]["hidden"])
        self.assertTrue(observed["cases"]["disabled"]["hidden"])
        self.assertFalse(observed["cases"]["configured"]["hidden"])
        self.assertTrue(all(item["callsBefore"] == 0 for item in observed["cases"].values()))
        self.assertEqual(observed["cases"]["configured"]["stale"], "")
        self.assertEqual(observed["cases"]["configured"]["feedback"],
                         "Texting is enabled for the verified phone. This confirms local consent. Check carrier delivery separately for each reply. Text HELP or Show my daily briefing to the number you verified with. Open the SMS inbox in VANCE to review requests. Text STOP to turn off texting.")
        self.assertEqual(observed["calls"], [{"sms_setup": True}, {"sms_setup": True}])

    def test_sms_inbox_shortcut_preserves_composer_and_ignores_stale_results(self):
        script = Path(__file__).resolve().parents[1] / "ui/app.js"
        driver = _DRIVER.split("(async()=>{")[0] + r"""
(async()=>{
 const assert=require("node:assert/strict"), native=[];
 const bridge={messageHandlers:{canvasAssignment:{postMessage:async q=>{native.push(q);return {status:"texting-disabled"};}}}};
 for(const [handler,accounts] of [[null,"sms"],[bridge,"canvas"]]){
   const p=await boot(handler,accounts);
   assert.equal(p.get("chat-sms-inbox").hidden,true);
   assert.equal(p.get("chat-sms-inbox").listeners.click,undefined);
   assert.deepEqual(p.calls.map(q=>q.cmd),["model-status"]);
 }
 const p=await boot(bridge,"sms");
 const button=p.get("chat-sms-inbox"), composer=p.get("chat-text"), transcript=p.get("chat-transcript");
 assert.equal(button.hidden,false);
 assert.deepEqual(p.calls.map(q=>q.cmd),["model-status"]);
 const first=deferred();
 p.handlers["texting-inbox"]=()=>first.promise;
 composer.value="Unfinished local draft";
 const pending=button.listeners.click();
 await flush();
 assert.equal(button.disabled,true);
 assert.equal(composer.value,"Unfinished local draft");
 await button.listeners.click();
 assert.deepEqual(p.calls.filter(q=>q.cmd==="texting-inbox"),[{cmd:"texting-inbox"}]);
 await p.run("clearChat()");
 assert.equal(button.disabled,false);
 composer.value="New draft after clear";
 const second=deferred();
 p.handlers["texting-inbox"]=()=>second.promise;
 const refreshed=button.listeners.click();
 first.resolve({status:"texting-inbox",messages:[{receipt:"stale",body:"Retired private message"}]});
 await pending;
 assert.equal(button.disabled,true);
 assert.doesNotMatch(transcript.textContent,/Retired private message/);
 second.resolve({status:"texting-inbox",messages:[{receipt:"current",body:"Current incoming SMS"}]});
 await refreshed;
 assert.equal(button.disabled,false);
 assert.equal(composer.value,"New draft after clear");
 assert.match(transcript.textContent,/Current incoming SMS/);
 assert.deepEqual(native.map(value=>JSON.stringify(value)),['{"cancel":true}']);
 composer.value="Show SMS inbox";
 p.handlers["texting-inbox"]=()=>({status:"texting-disabled",native_setup:true});
 await p.run("sendChat({preventDefault(){}})");
 assert.match(transcript.textContent,/Texting is off/);
 assert.deepEqual(native.map(value=>JSON.stringify(value)),['{"cancel":true}']);
 p.handlers["texting-inbox"]=async()=>{throw Error("unavailable");};
 await button.listeners.click();
 assert.equal(button.disabled,false);
 assert.match(transcript.textContent,/SMS inbox could not be loaded/);
 const staleAfterDisable=deferred();
 p.handlers["texting-inbox"]=()=>staleAfterDisable.promise;
 const loading=button.listeners.click();
 assert.equal(button.disabled,true);
 await p.get("setup-sms").listeners.click();
 assert.equal(button.disabled,false);
 staleAfterDisable.resolve({status:"texting-inbox",messages:[{receipt:"disabled",body:"Message read before disable"}]});
 await loading;
 assert.doesNotMatch(transcript.textContent,/Message read before disable/);
 assert.equal(native.at(-1).sms_setup,true);
 console.log("ok");
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
"""
        result = subprocess.run(["node", "-e", driver, str(script)], text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "ok")

    def test_professor_setup_guides_consent_before_canvas_without_promising_a_send(self):
        script = Path(__file__).resolve().parents[1] / "ui/app.js"
        driver = _DRIVER.split("(async()=>{")[0].replace(
            " setAttribute(){}", " focus(){this.focused=true;}\n setAttribute(){}").replace(
            'setupAccounts="")', 'setupAccounts="", instructor="available")').replace(
            "if(s.startsWith('meta'))", "if(s.includes('imperium-canvas-instructor'))return {content:instructor};if(s.startsWith('meta'))")
        driver += r"""
(async()=>{
 const assert=require("node:assert/strict"), calls=[];
 const bridge={messageHandlers:{canvasAssignment:{postMessage:async q=>{
   calls.push(q);
   if(q.workspace_action==="status") return {phase:"connected",generation:3,email:"sender@example.test",
     requested_purposes:["gmail-send"],granted_purposes:["gmail-send"]};
 }}}};
 const p=await boot(bridge,"google-workspace workspace-consent-gmail-send");
 const need=p.get("setup-need"), guidance=p.get("setup-need-guidance");
 need.value="professor";
 need.listeners.change();
 assert.match(guidance.textContent,/Connect Canvas with instructor access before reviewing a professor email/);
 assert.match(guidance.textContent,/You can approve Gmail sending access in Google Workspace now/);
 assert.doesNotMatch(guidance.textContent,/Unavailable in this build:.*Gmail sending/);
 const buttons=guidance.children.filter(item=>item.listeners.click);
 assert.deepEqual(buttons.map(item=>item.textContent),["Go to Google Workspace setup"]);
 buttons[0].listeners.click();
 assert.equal(p.get("setup-workspace-status").focused,true);
 p.run("showAccountAccessInChat()");
 const access=p.get("chat-transcript").textContent;
 assert.match(access,/Available to connect · Gmail sending · Approve sending access in Google Workspace/);
 assert.doesNotMatch(access,/Show Gmail send activity/);
 assert.match(access,/Check Gmail sending status/);
 const walk=node=>[node,...node.children.flatMap(walk)];
 const check=walk(p.get("chat-transcript")).find(node=>node.textContent==="Check Gmail sending status");
 await check.listeners.click();
 assert.match(p.get("chat-transcript").textContent,/Gmail sending access granted for sender@example.test/);
 const courses=await boot(bridge,"canvas google-workspace workspace-gmail-send","");
 const courseNeed=courses.get("setup-need"), courseGuidance=courses.get("setup-need-guidance");
 courseNeed.value="professor";
 courseNeed.listeners.change();
 assert.match(courseGuidance.textContent,/does not include all permissions needed to find instructors/);
 assert.match(courseGuidance.textContent,/Unavailable in this build: Canvas instructor access/);
 assert.deepEqual(courseGuidance.children.filter(item=>item.listeners.click).map(item=>item.textContent),
   ["Go to Google Workspace setup"]);
 courses.run("showChatHelp()");
 const sendPrompt=/Review the sender, recipient and exact message before a Gmail send/;
 assert.doesNotMatch(courses.get("chat-transcript").textContent,sendPrompt);
 courses.run("showAccountAccessInChat()");
 assert.match(courses.get("chat-transcript").textContent,/Review course and assignment information/);
 assert.doesNotMatch(courses.get("chat-transcript").textContent,/Review course, syllabus, instructor and assignment information/);
 const full=await boot(bridge,"canvas google-workspace workspace-gmail-send","available");
 full.run("showChatHelp()");
 assert.match(full.get("chat-transcript").textContent,sendPrompt);
 courseNeed.value="day";
 courseNeed.listeners.change();
 assert.match(courseGuidance.textContent,/Canvas supplies reviewed course deadlines/);
 assert.ok(courseGuidance.children.some(item=>item.textContent==="Go to Canvas setup"));
 assert.deepEqual(calls.map(q=>JSON.stringify(q)),['{"workspace_action":"status"}']);
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
"""
        result = subprocess.run(["node", "-e", driver, str(script)], text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_setup_needs_routes_only_to_configured_controls_without_opening_permissions(self):
        script = Path(__file__).resolve().parents[1] / "ui/app.js"
        driver = _DRIVER.split("(async()=>{")[0].replace(
            " setAttribute(){}", " focus(){this.focused=true;}\n setAttribute(){}")
        driver += r"""
(async()=>{
 const assert=require("node:assert/strict"), native=[];
 const bridge={messageHandlers:{canvasAssignment:{postMessage:async q=>{native.push(q);}}}};
 for(const [shell,flags] of [[null,"sms canvas"],[bridge,""]]){
   const p=await boot(shell,flags);
   assert.equal(p.get("setup-needs").hidden,true);
   assert.equal(p.get("setup-need").listeners.change,undefined);
 }
 const p=await boot(bridge,"canvas gmail-inbox sms");
 const need=p.get("setup-need"), guidance=p.get("setup-need-guidance");
 assert.equal(p.get("setup-needs").hidden,false);
 const choose=value=>{need.value=value;need.listeners.change();};
 const buttons=()=>guidance.children.filter(item=>item.listeners.click);
 const labels=()=>buttons().map(item=>item.textContent);
 choose("professor");
 assert.deepEqual(labels(),["Go to Canvas setup"]);
 assert.match(guidance.textContent,/Canvas.*instructor.*Gmail sending.*exact email/i);
 assert.match(guidance.textContent,/Unavailable in this build: Gmail sending/);
 buttons()[0].listeners.click();
 assert.equal(p.get("setup-canvas").focused,true);
 choose("day");
 assert.deepEqual(labels(),["Go to Canvas setup"]);
 assert.match(guidance.textContent,/Canvas supplies reviewed course deadlines/i);
 assert.doesNotMatch(guidance.textContent,/Calendar supplies availability/i);
 assert.match(guidance.textContent,/Unavailable in this build: Google Calendar/);
 choose("inbox");
 assert.deepEqual(labels(),["Go to Gmail inbox setup"]);
 assert.match(guidance.textContent,/sender and subject headers.*separate from Gmail sending/i);
 buttons()[0].listeners.click();
 assert.equal(p.get("inbox-connect").focused,true);
 choose("sms");
 assert.deepEqual(labels(),["Go to phone setup"]);
 assert.match(guidance.textContent,/Verify your phone.*SMS pilot inbox/);
 const shortcut=buttons()[0], target=p.get("setup-sms");
 target.closest=()=>p.get("setup-sms-group");
 shortcut.listeners.click();
 assert.equal(target.focused,undefined);
 assert.match(guidance.textContent,/currently unavailable/);
 target.closest=()=>null;
 shortcut.listeners.click();
 assert.equal(target.focused,true);
 choose("unrecognized");
 target.focused=false;
 shortcut.listeners.click();
 assert.equal(target.focused,false);
 assert.equal(guidance.textContent,"");
 const q=await boot(bridge,"gmail");
 q.get("setup-need").value="sms";
 q.get("setup-need").listeners.change();
 assert.match(q.get("setup-need-guidance").textContent,/Unavailable in this build: SMS/);
 assert.equal(q.get("setup-need-guidance").children.length,1);
 await p.get("skip-account-setup").listeners.click();
 assert.equal(p.get("account-setup").hidden,true);
 assert.deepEqual(native,[]);
 assert.deepEqual(p.calls.map(call=>call.cmd),["model-status"]);
 p.get("chat-text").value="Show account access";
 await p.run("sendChat({preventDefault(){}})");
 const chat=p.get("chat-transcript"), walk=node=>[node,...node.children.flatMap(walk)];
 const check=walk(chat).find(node=>node.textContent==="Check SMS status"&&node.listeners.click);
 assert.ok(check);
 assert.deepEqual(p.calls.map(call=>call.cmd),["model-status"]);
 p.handlers["texting-status"]=()=>({status:"texting-enabled"});
 await check.listeners.click();
 assert.match(chat.textContent,/Texting is enabled for the verified phone/);
 p.handlers["texting-status"]=()=>({status:"texting-disabled",body:"Should not display"});
 await check.listeners.click();
 assert.match(chat.textContent,/SMS status could not be confirmed/);
 assert.doesNotMatch(chat.textContent,/Should not display/);
 assert.deepEqual(native,[]);
 assert.deepEqual(p.calls.map(call=>call.cmd),["model-status","texting-status","texting-status"]);
 const delayed=deferred();
 p.handlers["texting-status"]=()=>delayed.promise;
 const old=check.listeners.click();
 const duplicate=check.listeners.click();
 p.handlers["texting-inbox"]=()=>({status:"texting-inbox",messages:[]});
 await p.get("chat-sms-inbox").listeners.click();
 delayed.resolve({status:"texting-disabled"});
 await Promise.all([old,duplicate]);
 assert.equal(p.calls.filter(q=>q.cmd==="texting-status").length,3);
 assert.match(chat.textContent,/SMS status changed while checking/);
 assert.doesNotMatch(chat.textContent,/Texting is off for this phone/);
 const previous=deferred();
 p.handlers["texting-status"]=()=>previous.promise;
 const previousCheck=check.listeners.click();
 p.get("chat-text").value="Show account access";
 await p.run("sendChat({preventDefault(){}})");
 const currentChecks=walk(chat).filter(node=>node.textContent==="Check SMS status"&&node.listeners.click);
 assert.equal(currentChecks.length,1);
 const [currentCheck]=currentChecks;
 assert.notEqual(currentCheck,check);
 previous.resolve({status:"texting-enabled"});
 await previousCheck;
 assert.doesNotMatch(chat.textContent,/Texting is enabled for the verified phone/);
 const callCount=p.calls.length;
 await check.listeners.click();
 assert.equal(p.calls.length,callCount);
 const afterClear=deferred();
 p.handlers["texting-status"]=()=>afterClear.promise;
 const pending=currentCheck.listeners.click();
 p.handlers["chat-clear"]=()=>({status:"cleared"});
 await p.run("clearChat()");
 afterClear.resolve({status:"texting-enabled"});
 await pending;
 assert.doesNotMatch(chat.textContent,/Texting is enabled for the verified phone/);


 console.log("ok");
})().catch(error=>{process.stderr.write(String(error.stack));process.exitCode=1;});
"""
        result = subprocess.run(["node", "-e", driver, str(script)], text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "ok")

    def test_confirmed_phone_setup_offers_one_explicit_inbox_handoff(self):
        script = Path(__file__).resolve().parents[1] / "ui/app.js"
        driver = _DRIVER.split("(async()=>{")[0].replace(
            " setAttribute(){}", " focus(){this.focused=true;}\n setAttribute(){}")
        driver += r"""
(async()=>{
 const assert=require("node:assert/strict"), native=[];
 let reply={status:"texting-link-pending"};
 const bridge={messageHandlers:{canvasAssignment:{postMessage:async q=>{native.push(q);return reply;}}}};
 const p=await boot(bridge,"sms");
 const handoff=p.get("setup-open-sms-inbox"), setup=p.get("setup-sms"), composer=p.get("chat-text");
 const status=p.get("setup-sms-status"), feedback=p.get("setup-sms-feedback");
 p.handlers["texting-setup-status"]=()=>({status:"texting-enabled"});
 await status.listeners.click();
 assert.match(feedback.textContent,/This confirms local consent.*Check carrier delivery separately for each reply/);
 assert.equal(handoff.hidden,false);
 assert.deepEqual(native,[]);
 assert.deepEqual(p.calls.map(q=>q.cmd),["model-status","texting-setup-status"]);
 p.handlers["texting-setup-status"]=()=>({status:"texting-disabled"});
 await status.listeners.click();
 assert.equal(handoff.hidden,true);
 assert.match(feedback.textContent,/keeps receipt IDs and reply status records.*no automatic expiry.*Open Manage SMS to verify the phone/);
 assert.deepEqual(native,[]);
 await handoff.listeners.click();
 assert.ok(!p.calls.some(q=>q.cmd==="texting-inbox"));
 p.handlers["texting-setup-status"]=()=>({status:"texting-link-proved"});
 await status.listeners.click();
 assert.match(feedback.textContent,/Phone verified.*Texting is still off.*Open Manage SMS/);
 assert.equal(handoff.hidden,true);
 assert.deepEqual(native,[]);
 const stale=deferred();
 p.handlers["texting-setup-status"]=()=>stale.promise;
 const checking=status.listeners.click();
 await setup.listeners.click();
 stale.resolve({status:"texting-link-proved"});
 await checking;
 assert.match(feedback.textContent,/reopen Manage SMS to check verification/i);
 assert.deepEqual(p.calls.map(q=>q.cmd),["model-status","texting-setup-status","texting-setup-status","texting-setup-status","texting-setup-status"]);
 p.calls.splice(1);
 native.splice(0);

 const staleAfterStop=deferred();
 p.handlers["texting-setup-status"]=()=>staleAfterStop.promise;
 const checkingBeforeStop=status.listeners.click();
 p.handlers["texting-inbox"]=()=>({status:"texting-disabled"});
 await p.run("showSMSInbox()");
 staleAfterStop.resolve({status:"texting-link-proved"});
 await checkingBeforeStop;
 assert.match(feedback.textContent,/SMS status changed while checking/);
 assert.doesNotMatch(feedback.textContent,/Phone verified/);
 assert.equal(handoff.hidden,true);
 assert.deepEqual(native,[]);
 p.calls.splice(1);

 assert.equal(handoff.hidden,true);
 await setup.listeners.click();
 assert.equal(handoff.hidden,true);
 reply={status:"texting-link-wait"};
 await setup.listeners.click();
 assert.equal(handoff.hidden,true);
 assert.match(p.get("setup-sms-feedback").textContent,/Reopen Manage SMS to check verification/);
 const delayed=deferred();
 reply=delayed.promise;
 const old=setup.listeners.click();
 await p.get("skip-account-setup").listeners.click();
 await p.get("open-account-setup").listeners.click();
 delayed.resolve({status:"texting-enabled"});
 await old;
 assert.equal(handoff.hidden,true);
 reply={status:"texting-enabled"};
 p.run('document.activeElement=document.querySelector("#setup-sms")');
 await setup.listeners.click();
 assert.equal(handoff.hidden,false);
 assert.equal(handoff.focused,true);
 assert.match(p.get("setup-account-status").textContent,/Open SMS inbox is available/);
 assert.deepEqual(p.calls.map(call=>call.cmd),["model-status"]);
 reply={status:"texting-disabled"};
 await setup.listeners.click();
 assert.equal(handoff.hidden,true);
 assert.match(p.get("setup-sms-feedback").textContent,/Stored incoming message text was cleared.*keeps receipt IDs and reply status records/);
 await handoff.listeners.click();
 assert.deepEqual(p.calls.map(call=>call.cmd),["model-status"]);
 reply={status:"texting-enabled"};
 await setup.listeners.click();
 await p.run("clearChat()");
 assert.equal(handoff.hidden,true);
 handoff.focused=false;
 p.run('document.activeElement=document.querySelector("#chat-text")');
 await setup.listeners.click();
 assert.equal(handoff.hidden,false);
 assert.equal(handoff.focused,false);
 composer.value="My unrelated chat draft";
 const inbox=deferred();
 p.handlers["texting-inbox"]=()=>inbox.promise;
 const ticket=p.run("chatTicket");
 const viewing=handoff.listeners.click();
 await handoff.listeners.click();
 assert.equal(p.run("chatTicket"),ticket);
 assert.equal(p.get("account-setup").hidden,true);
 assert.equal(handoff.hidden,true);
 assert.equal(composer.value,"My unrelated chat draft");
 assert.equal(p.calls.filter(call=>call.cmd==="texting-inbox").length,1);
 inbox.resolve({status:"texting-inbox",messages:[{receipt:"first",body:"First incoming SMS"}]});
 await viewing;
 assert.match(p.get("chat-transcript").textContent,/First incoming SMS/);
 await p.get("open-account-setup").listeners.click();
 const outdatedStatus=deferred();
 p.handlers["texting-setup-status"]=()=>outdatedStatus.promise;
 const checkingOldStatus=status.listeners.click();
 await p.get("skip-account-setup").listeners.click();
 await p.get("open-account-setup").listeners.click();
 outdatedStatus.resolve({status:"texting-disabled"});
 await checkingOldStatus;
 assert.match(p.get("chat-transcript").textContent,/First incoming SMS/);
 p.handlers["texting-setup-status"]=()=>({status:"texting-disabled"});
 await status.listeners.click();
 assert.doesNotMatch(p.get("chat-transcript").textContent,/First incoming SMS/);
 assert.equal(composer.value,"My unrelated chat draft");
 assert.equal(handoff.hidden,true);
 assert.equal(p.calls.filter(call=>call.cmd==="texting-inbox").length,1);
 await setup.listeners.click();
 const retired=deferred(), fresh=deferred();
 p.handlers["texting-inbox"]=()=>retired.promise;
 const retiring=handoff.listeners.click();
 await p.run("clearChat()");
 p.handlers["texting-inbox"]=()=>fresh.promise;
 const next=p.get("chat-sms-inbox").listeners.click();
 retired.resolve({status:"texting-inbox",messages:[{receipt:"retired",body:"Retired SMS"}]});
 await retiring;
 assert.doesNotMatch(p.get("chat-transcript").textContent,/Retired SMS/);
 assert.equal(p.get("chat-sms-inbox").disabled,true);
 fresh.resolve({status:"texting-inbox",messages:[]});
 await next;
 assert.equal(p.get("chat-sms-inbox").disabled,false);
 assert.equal(native.filter(q=>q.sms_setup===true).length,8);
 console.log("ok");
})().catch(error=>{process.stderr.write(String(error.stack));process.exitCode=1;});
"""
        result = subprocess.run(["node", "-e", driver, str(script)], text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "ok")
