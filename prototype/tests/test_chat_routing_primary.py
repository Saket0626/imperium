"""Observed hidden-selection routing defects reproduced through the actual UI script."""
import json
from pathlib import Path
import subprocess
import unittest
from tests.test_chat_start import _DRIVER


class RoutingBoundaryTests(unittest.TestCase):
    def run_script(self, scenario, *, canvas_origin="fixture-token", synthetic_audio=False):
        prefix = _DRIVER.split('(async()=>{')[0].replace(
            "window:{addEventListener(){},dispatchEvent(){}}",
            'window:{events:new Map(),addEventListener(name, callback){this.events.set(name,callback);if(name==="focus")this.onFocus=callback;},dispatchEvent(event){this.events.get(event.type)?.(event);}}',
        ).replace(
            "if(s.includes('imperium-setup-accounts'))",
            f"if(s.includes('imperium-canvas-origin'))return {{content:{json.dumps(canvas_origin)}}};"
            "if(s.includes('imperium-canvas-instructor'))return {content:setupAccounts.includes('canvas-instructor-test')?'available':''};if(s.includes('imperium-discord-signed-installation'))return {content:setupAccounts.includes('discord-signed-test')?'available':''};if(s.includes('imperium-discord-oauth'))return {content:setupAccounts.includes('discord-test')?'available':''};if(s.includes('imperium-browser-text') && setupAccounts.includes('browser-test'))return {content:'available'};if(s.includes('imperium-setup-accounts'))",
        )
        prefix = prefix.replace(
            'setTimeout(f){timers.push(f);}',
            'setTimeout(f){timers.push(f);return f;},clearTimeout(f){const i=timers.indexOf(f);if(i>=0)timers.splice(i,1);}',
        )
        if synthetic_audio:
            prefix = prefix.replace(' setAttribute(){}', ' focus(){} setAttribute(){}').replace(
                'const b=JSON.parse(o.body);',
                "const b=url==='/api/asr-file'?{cmd:'audio-binary'}:JSON.parse(o.body);",
            ).replace('return {json:async()=>result};', 'return {ok:true,json:async()=>result};')
        script=prefix+'\n(async()=>{'+scenario+"\n})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});"
        result=subprocess.run(['node','-e',script,str(Path(__file__).resolve().parents[1]/'ui/app.js')],capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr);self.assertTrue(result.stdout)
        return json.loads(result.stdout)

    def test_unresolved_canvas_question_can_show_only_the_current_reviewed_lines(self):
        rows = self.run_script(r"""
 const rows=[], origin="https://school.example.test";
 for(const mode of ["missing","duplicate","stale","setup","cleared","exact"]){
   const native=[], ticket="a".repeat(32);
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     native.push(q);
     if(!q.assignment_id)return null;
     const text=q.assignment_id==="12"?"Question 3: Replacement only.":
       mode==="duplicate"?"Question 11: First synthetic question.\n11) Duplicate synthetic question.":
       mode==="exact"?"Question 11: Exact synthetic question.\nQuestion 12: Separate.":
       "Start here.\nQuestion 12: Synthetic line already reviewed.";
     return {profile:"canvas-tutoring-text-v1",origin,course_id:q.course_id,assignment_id:q.assignment_id,
       locator:"/description",text,resource_sha256:"b".repeat(64),omitted_link_destinations:0,professor_ticket:ticket};
   }}}},"canvas");
   await p.get("skip-account-setup").listeners.click();
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const button=label=>walk(chat).findLast(n=>n._text===label&&n.listeners.click&&!n.disabled);
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   await say("Read Canvas assignment 11 in course 82");
   await say("Show question 11 from this assignment");
   const lines=button("Show reviewed assignment lines");
   if(mode==="stale")await say("Read Canvas assignment 12 in course 82");
   if(mode==="setup")await p.get("open-account-setup").listeners.click();
   if(mode==="cleared")await p.run("clearChat()");
   const requests=native.length,local=p.calls.length;
   await lines?.listeners.click();
   const card=chat.children.find(n=>n.textContent.startsWith("Canvas assignment lines"));
   rows.push({mode,offered:!!lines,card:card?.textContent||"",noRead:native.length===requests&&p.calls.length===local});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(mode=row["mode"]):
                mode = row["mode"]
                self.assertEqual(row["offered"], mode != "exact")
                self.assertEqual(bool(row["card"]), mode in ("missing", "duplicate"))
                self.assertTrue(row["noRead"])
                if mode == "missing":
                    self.assertIn("2. Question 12: Synthetic line already reviewed.", row["card"])
                if mode == "duplicate":
                    self.assertIn("2. 11) Duplicate synthetic question.", row["card"])

    def test_assignment_instructor_subject_discloses_unconfirmed_question_reference(self):
        rows = self.run_script(r"""
 const rows=[], origin="https://school.example.test", ticket="d".repeat(32);
 for(const mode of ["exact","absent","duplicate","general"]){
   const native=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     native.push(q);
     if(!q.assignment_id)return null;
     const text=mode==="duplicate"?"Question 11: First reviewed item.\n11) Repeated number.":
       mode==="exact"?"Question 11: Exact reviewed item.":"Question 12: Another reviewed item.";
     return {profile:"canvas-tutoring-text-v1",origin,course_id:q.course_id,assignment_id:q.assignment_id,
       locator:"/description",text,resource_sha256:"b".repeat(64),omitted_link_destinations:0,professor_ticket:ticket};
   }}}},"canvas");
   await p.get("skip-account-setup").listeners.click();
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   await say("Read Canvas assignment 11 in course 82");
   await say("Email this assignment’s instructor"+(mode==="general"?"":" about question eleven"));
   const text=p.get("chat-transcript").textContent;
   rows.push({mode,native,text,local:p.calls.map(q=>q.cmd)});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(mode=row["mode"]):
                disclose = row["mode"] in ("absent", "duplicate")
                self.assertEqual("Question 11 came from your request." in row["text"], disclose)
                self.assertEqual("The reviewed assignment did not confirm a unique match." in row["text"], disclose)
                self.assertEqual(row["native"], [
                    {"course_id": "82", "assignment_id": "11"},
                    {"assignment_professor_ticket": "d" * 32},
                ])
                self.assertEqual(row["local"], ["model-status"])

    def test_professor_followup_uses_the_current_reviewed_question_only(self):
        rows = self.run_script(r"""
 const rows=[], origin="https://school.example.test", approval="a".repeat(32), digest="b".repeat(64);
 for(const mode of ["shown","explained","updated","bad-explanation","changed-source","plain","missing","invalid","lines","replaced","setup","cleared","connection"]){
   const native=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     native.push(q);
     const text="Question 11: Compare the entries.\nQuestion 12: Separate work.";
     const assignment={profile:"canvas-tutoring-text-v1",origin,course_id:"82",
       assignment_id:q.assignment_id||"11",locator:"/description",text,
       resource_sha256:digest,omitted_link_destinations:0,professor_ticket:approval};
     if(q.assignment_id)return assignment;
     if(q.question_number)return {...assignment,question_number:q.question_number,
       resource_sha256:mode==="changed-source"?"c".repeat(64):digest,
       explanation:{answer:"Synthetic explanation.",evidence_ids:[mode==="bad-explanation"?"u1":"u0"],limit_ids:[]}};
     if(q.assignment_professor_ticket)return {profile:"canvas-discover-syllabus-v1",origin,course_id:"82",
       contacts:[],resource_sha256:digest,draft_ticket:"d".repeat(32),
       teachers:[{name:"Synthetic instructor",address:"teacher@example.test",section_id:"3"}],student_sections:["3"]};
     return null;
   }}}},"canvas");
   await p.get("skip-account-setup").listeners.click();
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   await say("Read Canvas assignment 11 in course 82");
   if(["explained","bad-explanation","changed-source"].includes(mode))await say("Explain question eleven from this assignment");
   else if(mode!=="plain")await say("Show question 11 from this assignment");
   if(mode==="missing")await say("Show question 77 from this assignment");
   if(mode==="invalid")await say("Show question ninety eleven from this assignment");
   if(mode==="updated")await say("Show question 12 from this assignment");
   if(mode==="lines")await say("Show assignment lines");
   if(mode==="replaced")await say("Read Canvas assignment 12 in course 82");
   if(mode==="setup"){
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
   }
   if(mode==="cleared")await p.run("clearChat()");
   if(mode==="connection")p.run("window.dispatchEvent({type:'imperium-canvas-connection-changed',detail:{initial:false}})");
   const before=native.length, prior=p.calls.length;
   await say("Draft an email to my professor about that question: Could you explain where to start?");
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const choice=walk(chat).find(n=>n._text.includes("Synthetic instructor")&&n.listeners.click&&!n.disabled);
   if(choice){
     await choice.listeners.click();
     await say("Review my professor draft");
   }
   rows.push({mode,native:native.slice(before),requests:p.calls.slice(prior),
     text:chat.textContent});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(mode=row["mode"]):
                ready = row["mode"] in ("shown", "explained", "updated", "bad-explanation")
                if row["mode"] == "bad-explanation":
                    self.assertIn("Local AI did not return a supported explanation", row["text"])
                number = 12 if row["mode"] == "updated" else 11
                self.assertEqual(row["native"], [
                    {"assignment_professor_ticket": "a" * 32},
                    {"draft_ticket": "d" * 32, "teacher_index": 0, "draft_local_only": True,
                     "message_subject": f"Question {number} about Canvas assignment 11",
                     "message_body": "Could you explain where to start?"},
                ] if ready else [])
                self.assertEqual(row["requests"], [])
                if not ready:
                    self.assertIn("Show or explain the exact assignment question", row["text"])

    def test_relative_canvas_explanation_keeps_the_exact_reviewed_question(self):
        rows = self.run_script(r"""
 const rows=[], origin="https://school.example.test", approval="a".repeat(32), digest="b".repeat(64);
 for(const mode of ["ready","fresh","unspecified","wrong-turn","expired","ordinary"]){
   const native=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     native.push(q);
     const assignment={profile:"canvas-tutoring-text-v1",origin,course_id:"82",assignment_id:"11",
       locator:"/description",text:"Question 11: Original.\nQuestion 12: Another reviewed question.",
       resource_sha256:digest,omitted_link_destinations:0,professor_ticket:approval};
     if(q.assignment_id)return assignment;
     if(mode==="expired")return null;
     if(q.question_number)return {...assignment,question_number:q.question_number,
       explanation:{answer:"Synthetic explanation",evidence_ids:[q.question_number==="12"?"u1":"u0"],limit_ids:[]}};
     return null;
   }}}},"canvas");
   await p.get("skip-account-setup").listeners.click();
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   if(mode!=="ordinary")await say("Read Canvas assignment 11 in course 82");
   if(!["unspecified","ordinary"].includes(mode))await say("Show question 11 from this assignment");
   if(mode==="fresh")await say("Show question 12 from this assignment");
   if(mode==="wrong-turn")await say("Show question 99 from this assignment");
   const before=native.length;
   await say("Help me understand that question.");
   rows.push({mode,native:native.slice(before),text:p.get("chat-transcript").textContent,
     other:p.calls.filter(q=>q.cmd!=="model-status")});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(mode=row["mode"]):
                mode = row["mode"]
                number = "12" if mode == "fresh" else "11"
                attempted = mode in ("ready", "fresh", "expired")
                self.assertEqual(row["native"], [
                    {"assignment_professor_ticket": "a" * 32, "question_number": number},
                ] if attempted else [])
                self.assertEqual(row["other"], [{"cmd": "model-start"}] if mode == "ordinary" else [])
                if mode in ("ready", "fresh"):
                    self.assertIn(f"Local explanation of question {number}", row["text"])
                elif mode == "expired":
                    self.assertIn("No question explanation was returned", row["text"])
                elif mode != "ordinary":
                    self.assertIn("Show the exact assignment question", row["text"])

    def test_canvas_assignment_page_retires_on_access_or_setup_change(self):
        for source in ("setup", "canvas"):
            with self.subTest(source=source):
                rows = self.run_script("const source = " + json.dumps(source) + ";\n" + r"""
 const rows=[], origin="https://school.example.test";
 for(const boundary of ["course","pending-list","fresh","choice","page","pending-page","initial-page","current-page"]){
   const calls=[], pending=deferred(), started=deferred();
   const listing=(title,next)=>({profile:"canvas-discover-assignments-v1",origin,course_id:"82",
     coverage_complete:false,matches:[{assignment_id:"6",title}],
     assignment_list_ticket:"a".repeat(32),...(next?{next_page_available:true}:{})});
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(q.course_clue)return {profile:"canvas-discover-courses-v1",origin,course_clue:q.course_clue,
       coverage_complete:false,matches:[q.course_clue==="BUS" ?
         {course_id:"43",code:"BUS",name:"Business"} : {course_id:"82",code:"ACCT",name:"Accounting"}]};
     if(q.assignment_course_id==="43")return {...listing("Fresh page",false),course_id:"43"};
     if(q.assignment_course_id){
       if(boundary!=="pending-list")return listing("First page",true);
       started.resolve();
       return pending.promise;
     }
     started.resolve();
     return boundary==="pending-page" ? pending.promise : listing("Second page",false);
   }}}},"canvas");
   await p.get("skip-account-setup").listeners.click();
   const transcript=p.get("chat-transcript"), walk=n=>[n,...n.children.flatMap(walk)];
   const button=label=>walk(transcript).find(n=>n._text===label && n.listeners.click);
   const click=label=>button(label).listeners.click();
   const change=async(initial=false)=>{
     if (source==="canvas") {
       p.run("window.dispatchEvent({type:'imperium-canvas-connection-changed',detail:{initial:"+initial+"}})");
       return;
     }
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
   };
   p.get("chat-text").value="List Canvas assignments in ACCT";
   await p.run("sendChat({preventDefault(){}})");
   const course = "ACCT · Accounting", first = "First page · Canvas assignment 6";
   if(boundary==="course")await change();
   const openList = click(course);
   if(boundary==="pending-list"){
     await started.promise;
     await change();
     pending.resolve(listing("First page",true));
   }
   await openList;
   if(boundary==="course" || boundary==="pending-list"){
     rows.push({boundary,calls:calls.length,first:Boolean(button(first)),busy:p.run("chatBusy"),retired:button(course).disabled});
     continue;
   }
   if(boundary==="fresh"){
     await change();
     await click("Review next Canvas assignment page");
     p.get("chat-text").value="List Canvas assignments in BUS";
     await p.run("sendChat({preventDefault(){}})");
     await click("BUS · Business");
     rows.push({boundary,calls,fresh:Boolean(button("Fresh page · Canvas assignment 6")),
       busy:p.run("chatBusy"),retired:button(first).disabled});
     continue;
   }
   if(boundary==="pending-page"){
     const work=click("Review next Canvas assignment page");
     await started.promise;
     await change();
     pending.resolve(listing("Second page",false));
     await work;
   }else{
     if(boundary!=="current-page" && (source==="canvas" || boundary!=="initial-page"))await change(boundary==="initial-page");
     await click(boundary==="choice"?"First page · Canvas assignment 6":"Review next Canvas assignment page");
   }
   rows.push({boundary,calls:calls.length,second:transcript.textContent.includes("Second page"),
      busy:p.run("chatBusy"),retired:button("First page · Canvas assignment 6").disabled});
 }
 process.stdout.write(JSON.stringify(rows));
""")
                self.assertEqual(rows, [
                    {'boundary': 'course', 'calls': 1, 'first': False, 'busy': False, 'retired': True},
                    {'boundary': 'pending-list', 'calls': 2, 'first': False, 'busy': False, 'retired': True},
                    {'boundary': 'fresh', 'calls': [dict(course_clue='ACCT'), dict(assignment_course_id='82'),
                        dict(course_clue='BUS'), dict(assignment_course_id='43')], 'fresh': True,
                     'busy': False, 'retired': True},
                    {'boundary': 'choice', 'calls': 2, 'second': False, 'busy': False, 'retired': True},
                    {'boundary': 'page', 'calls': 2, 'second': False, 'busy': False, 'retired': True},
                    {'boundary': 'pending-page', 'calls': 3, 'second': False, 'busy': False, 'retired': True},
                    {'boundary': 'initial-page', 'calls': 3, 'second': True, 'busy': False, 'retired': True},
                    {'boundary': 'current-page', 'calls': 3, 'second': True, 'busy': False, 'retired': True},
                ])

    def test_canvas_deadline_pagination_preserves_exact_receipts_and_order(self):
        rows = self.run_script(r"""
 const rows=[], origin="https://school.example.test";
 const window={start_day:"2030-03-10",end_day:"2030-03-11",zone:"America/Chicago"};
 for(const mode of ["exact","ticket-array","row-extras","unresolved-date","bad-next"]){
   const calls=[], ticket="a".repeat(32);
   const dated={assignment_id:"6",title:"Later reviewed deadline",due_state:"value",due_at:"2030-03-10T09:00:00.000002Z"};
   const unknown={assignment_id:"7",title:"Unresolved fixture date",due_state:"unknown-offset",due_at:"2030-03-10T09:00:00-00:00"};
   if(mode==="row-extras")dated.body="Unreviewed payload";
   if(mode==="unresolved-date")unknown.due_at="2030-02-30T09:00:00-00:00";
   const first={profile:"canvas-discover-assignment-deadlines-v1",origin,course_id:"82",deadline_window:window,
      coverage_complete:false,assignment_list_ticket:mode==="ticket-array"?[ticket]:ticket,
      next_page_available:true,in_window:[dated],unresolved:[unknown],outside_window_count:0};
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(q.course_clue)return {profile:"canvas-discover-courses-v1",origin,course_clue:q.course_clue,
       matches:[{course_id:"82",code:"ACCT",name:"Accounting"}],coverage_complete:false};
     if(q.assignment_course_id)return first;
     const {next_page_available,...more}=first;
     return {...more,assignment_list_ticket:mode==="bad-next"?["b".repeat(32)]:"b".repeat(32),
       in_window:[{assignment_id:"8",title:"Earlier reviewed deadline",due_state:"value",due_at:"2030-03-10T09:00:00.000001Z"}],
       unresolved:[]};
   }}}},"canvas");
   await p.get("skip-account-setup").listeners.click();
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   await say("Review Canvas deadlines in ACCT from 2030-03-10 to 2030-03-11 in America/Chicago.");
   await say("Choose Canvas course one.");
   const next=walk(chat).find(n=>n._text==="Review next Canvas deadline page"&&n.listeners.click);
   if(next){await next.listeners.click();await next.listeners.click();}
   const panel=walk(chat).find(n=>n.children[0]?._text==="Deadlines from 2 reviewed pages");
   rows.push({mode,calls,combined:panel?.textContent??"",text:chat.textContent,
     next:Boolean(next),retired:next?.disabled??false,busy:p.run("chatBusy")});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 5)
        for row in rows:
            with self.subTest(mode=row["mode"]):
                mode = row["mode"]
                first_valid = mode in ("exact", "bad-next")
                self.assertEqual(row["calls"], [dict(course_clue="ACCT"), dict(
                    assignment_course_id="82", deadline_window=dict(
                        start_day="2030-03-10", end_day="2030-03-11", zone="America/Chicago"))] +
                    ([dict(assignment_list_ticket="a"*32)] if first_valid else []))
                self.assertEqual(row["next"], first_valid)
                self.assertEqual(row["retired"], first_valid)
                self.assertEqual("Unresolved fixture date" in row["text"], first_valid)
                self.assertEqual("Earlier reviewed deadline" in row["text"], mode == "exact")
                if mode == "exact":
                    self.assertLess(row["combined"].index("Earlier reviewed deadline"),
                                    row["combined"].index("Later reviewed deadline"))
                else:
                    self.assertIn("The assignment list was unavailable or canceled.", row["text"])
                    self.assertEqual(row["combined"], "")
                self.assertFalse(row["busy"])

    def test_canvas_deadline_choices_require_the_selected_civil_window(self):
        rows = self.run_script(r"""
 const rows=[], origin="https://school.example.test";
 for(const [mode,due,wanted] of [
     ["spring-start","2030-03-10T06:00:00Z",true],
     ["spring-last-microsecond","2030-03-11T04:59:59.999999Z",true],
     ["spring-before","2030-03-10T05:59:59.999999Z",false],
     ["spring-end","2030-03-11T05:00:00Z",false],
     ["spring-offset","2030-03-10T00:05:00-06:00",true],
     ["fall-first","2030-11-03T01:30:00-05:00",true],
     ["fall-repeat","2030-11-03T01:30:00-06:00",true],
     ["fall-end","2030-11-04T06:00:00Z",false],
     ["impossible","2030-02-30T10:00:00Z",false],
     ["epoch-before","1969-12-31T23:59:59.999999Z",false],
     ["epoch-start","1970-01-01T00:00:00Z",true],
     ["trailing-newline","2030-03-10T13:00:00Z\n",false],
     ["unknown-offset","2030-03-10T06:00:00-00:00",false],
 ]){
   const fall=mode.startsWith("fall");
   const agenda=mode.startsWith("epoch")?{start_day:"1970-01-01",end_day:"1970-01-02",zone:"UTC"}:
     {start_day:fall?"2030-11-03":"2030-03-10",end_day:fall?"2030-11-04":"2030-03-11",zone:"America/Chicago"};
   const calls=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(q.course_clue)return {profile:"canvas-discover-courses-v1",origin,course_clue:q.course_clue,
       matches:[{course_id:"82",code:"ACCT",name:"Accounting"}],coverage_complete:false};
     return {profile:"canvas-discover-assignment-deadlines-v1",origin,course_id:"82",deadline_window:agenda,
       coverage_complete:false,assignment_list_ticket:"a".repeat(32),
       in_window:[{assignment_id:"6",title:"Deadline fixture canary",due_state:"value",due_at:due}],
       unresolved:[],outside_window_count:0};
   }}}},"canvas");
   await p.get("skip-account-setup").listeners.click();
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   await say("Review Canvas deadlines in ACCT from "+agenda.start_day+" to "+agenda.end_day+" in "+agenda.zone+".");
   await say("Choose Canvas course one.");
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   rows.push({mode,wanted,agenda,calls,visible:chat.textContent.includes("Deadline fixture canary"),
     briefing:walk(chat).some(n=>n._text==="Show this page beside my daily briefing"&&n.listeners.click),
     refused:chat.textContent.includes("The assignment list was unavailable or canceled."),busy:p.run("chatBusy")});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 13)
        for row in rows:
            with self.subTest(mode=row['mode']):
                self.assertEqual(row['calls'], [dict(course_clue='ACCT'),dict(
                    assignment_course_id='82',deadline_window=row['agenda'])])
                self.assertEqual(row['visible'], row['wanted'])
                self.assertEqual(row['briefing'], row['wanted'])
                self.assertEqual(row['refused'], not row['wanted'])
                self.assertFalse(row['busy'])

    def test_canvas_deadline_briefing_retires_on_access_or_setup_change(self):
        for source in ("setup", "canvas"):
            with self.subTest(source=source):
                rows = self.run_script("const source = " + json.dumps(source) + ";\n" + r"""
 const rows=[], origin="https://school.example.test";
 const window={start_day:"2030-12-03",end_day:"2030-12-04",zone:"America/Chicago"};
 for(const boundary of ["old-button","pending-plan"]){
   const pending=deferred(), started=deferred();
   let reviews=0;
   const receipt={origin,course_id:"82",deadline_window:window};
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     if(q.course_clue)return {profile:"canvas-discover-courses-v1",origin,course_clue:q.course_clue,
       matches:[{course_id:"82",code:"ACCT",name:"Accounting"}],coverage_complete:false};
     if(q.assignment_course_id)return {...receipt,profile:"canvas-discover-assignment-deadlines-v1",
       coverage_complete:false,assignment_list_ticket:"a".repeat(32),
       in_window:[{assignment_id:"6",title:"Synthetic assignment",due_state:"value",due_at:"2030-12-03T15:00:00Z"}],
       unresolved:[],outside_window_count:0};
     reviews++;
     return {...receipt,profile:"canvas-deadline-briefing-review-v1"};
   }}}},"canvas");
   await p.get("skip-account-setup").listeners.click();
   const change=async()=>{
     if (source==="canvas") {
       p.run("window.dispatchEvent({type:'imperium-canvas-connection-changed',detail:{initial:false}})");
       return;
     }
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
   };
   p.handlers["reviewed-day-plan"]=()=>{started.resolve();return boundary==="pending-plan"?pending.promise:{};};
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   await say("Review Canvas deadlines in ACCT from 2030-12-03 to 2030-12-04 in America/Chicago.");
   await say("Choose Canvas course one.");
   const transcript=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const button=walk(transcript).find(n=>n._text==="Show this page beside my daily briefing");
   if(boundary==="old-button")await change();
   const work=button.listeners.click();
   if(boundary==="pending-plan"){
     await started.promise;
     await change();
     pending.resolve({});
   }
   await work;
   rows.push({boundary,reviews,plans:p.calls.filter(q=>q.cmd==="reviewed-day-plan").length,
     staleNote:transcript.textContent.includes("A current reviewed briefing was not available"),
     busy:p.run("chatBusy"),retired:button.disabled});
 }
 process.stdout.write(JSON.stringify(rows));
""")
                self.assertEqual(rows, [
                    {'boundary': 'old-button', 'reviews': 0, 'plans': 0, 'staleNote': False, 'busy': False, 'retired': True},
                    {'boundary': 'pending-plan', 'reviews': 1, 'plans': 1, 'staleNote': False, 'busy': False, 'retired': True},
                ])

    def test_expired_instructor_prompt_does_not_block_set_aside_wording(self):
        row = self.run_script(r"""
 const calls=[], origin="https://school.example.test";
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
   calls.push(q);
   if(q.course_clue)return {profile:"canvas-discover-courses-v1",origin,course_clue:q.course_clue,
     coverage_complete:false,matches:[{course_id:"82",code:"ACCT",name:"Accounting"}]};
   if(q.syllabus_course_id)return {profile:"canvas-discover-syllabus-v1",origin,course_id:"82",
     draft_ticket:"d".repeat(32),resource_sha256:"a".repeat(64),omitted_contacts:0,contacts:[],
     student_sections:["3"],teachers:[{name:"Instructor",address:"teacher@example.test",section_id:"3"}]};
   return null;
 }}}},"canvas gmail");
 await p.get("skip-account-setup").listeners.click();
 const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
 const transcript=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
 const click=label=>walk(transcript).find(n=>n._text.startsWith(label)&&n.listeners.click).listeners.click();
 await say("Draft an email to my ACCT professor: I missed class.");
 await click("ACCT · Accounting");
 await click("Draft to Instructor");
 await say("Set this professor draft aside.");
 await say("Who teaches my class?");
 await say("Resume set-aside professor wording.");
 const blocked=Boolean(p.run("setAsideProfessorWording"));
 await p.get("open-account-setup").listeners.click();
 await p.get("skip-account-setup").listeners.click();
 const before=calls.length;
 await say("Resume set-aside professor wording.");
 const retired=!p.run("setAsideProfessorWording"), prompt=p.run("pendingProfessorCourse");
 process.stdout.write(JSON.stringify({blocked,retired,operations:calls.slice(before),
   draftOnly:prompt?.draftOnly,wording:prompt?.wording}));
""")
        self.assertEqual(row, {'blocked': True, 'retired': True, 'operations': [],
                               'draftOnly': True, 'wording': 'I missed class.'})

    def test_history_ignores_late_titles_after_setup_closes_drawer(self):
        row = self.run_script(r"""
 const p=await boot(),entered=deferred(),held=deferred();
 const drawer=p.get("chat-history"), status=p.get("conversation-history-status");
 const query=p.get("conversation-history-query");
 query.value="Previously entered search";
 const data={status:"conversation-history",epoch:"synthetic-epoch",entries:[
   {title:"Synthetic old conversation",source_id:"local:synthetic",digest:"a".repeat(64),selection_proof:"b".repeat(64)}]};
 p.handlers["conversation-history-list"]=()=>{entered.resolve();return held.promise;};
 drawer.open=true;
 const work=drawer.listeners.toggle();
 await entered.promise;
 await p.get("open-account-setup").listeners.click();
 held.resolve(data);
 await work;
 const rows=p.get("conversation-history-rows");
 const stale={open:drawer.open,text:rows.textContent,status:status.textContent,query:query.value};
 p.handlers["conversation-history-list"]=()=>data;
 drawer.open=true;
 await drawer.listeners.toggle();
 process.stdout.write(JSON.stringify({stale,fresh:rows.textContent.includes("Synthetic old conversation")}));
""")
        self.assertEqual(row, {'stale': {'open': False, 'text': '', 'status': '', 'query': ''}, 'fresh': True})

    def test_estimate_preview_rejects_work_overlapping_fixed_commitment(self):
        row = self.run_script(r"""
 const p=await boot();
 const id="00000000-0000-4000-8000-000000000004";
 const choice={id,expected_minutes:60,minutes:90,source_sha256:"a".repeat(64),generation:1};
 const first="2030-12-03T14:00:00Z", last="2030-12-03T15:00:00Z";
 const work={id,kind:"work",start:first,end:last};
 const plan=(overlap)=>({status:"answered",tool:"day.reviewed",authority:"read-only-tools",reply:"Synthetic estimate",
   effects:[],data:{effects:[],planning_window:{start:"2030-12-03T12:00:00Z",end:"2030-12-04T12:00:00Z"},
     rows:[{id,human:{title:"Synthetic work"},normalized:{minutes:60},
       citation:{sha256:choice.source_sha256,grant_generation:1}}],
     proposal:{authority:"proposal-only",work_estimate:{...choice,previous_placed:60,proposed_placed:60},
       work_estimate_impact:{standard_work_minutes:60,buffered_work_minutes:60,
         work_items_starting_later:0,work_items_without_a_block:0},
       blocks:[work,{kind:"fixed",start:overlap?first:last,end:"2030-12-03T16:00:00Z"}]}}});
 const transcript=p.get("chat-transcript");
 const previews=()=>transcript.children.filter(n=>n.textContent.startsWith("Work estimate preview")).length;
 p.handlers["reviewed-day-work-estimate"]=()=>plan(true);
 const preview=()=>p.run('previewWorkEstimate("Synthetic work",'+JSON.stringify(choice)+',()=>true,null)');
 await preview();
 const bad=previews(), refused=transcript.textContent.includes("could not be previewed");
 p.handlers["reviewed-day-work-estimate"]=()=>plan(false);
 await preview();
 process.stdout.write(JSON.stringify({bad,refused,adjacent:previews(),busy:p.run("chatBusy")}));
""")
        self.assertEqual(row, {'bad': 0, 'refused': True, 'adjacent': 1, 'busy': False})

    def test_workflow_demonstration_restarts_after_account_setup_change(self):
        row = self.run_script(r"""
 const p=await boot(), entered=deferred(), held=deferred();
 const plan={status:"answered",tool:"day.reviewed",authority:"read-only-tools",reply:"Synthetic demo plan",
   effects:[],data:{effects:[],coverage:"no reviewed rows selected"}};
 const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
 const change=async()=>{
   await p.get("open-account-setup").listeners.click();
   await p.get("skip-account-setup").listeners.click();
 };
 p.handlers["reviewed-day-briefing"]=()=>{entered.resolve();return held.promise;};
 await say("Start workflow demonstration");
 const work=say("Demonstrate daily briefing");
 await entered.promise;
 await change();
 held.resolve(plan);
 await work;
 const current=()=>p.run("currentWorkflowDemo()?.steps.length ?? null");
 const retired=current();
 const transcript=p.get("chat-transcript");
 const stale=transcript.textContent.includes("Daily briefing");
 p.handlers["reviewed-day-briefing"]=()=>plan;
 await say("Start workflow demonstration");
 await say("Demonstrate daily briefing");
 const recorded=current();
 await say("Finish workflow demonstration");
 const walk=n=>[n,...n.children.flatMap(walk)];
 const check=walk(transcript).find(n=>n._text==="Check current reviewed inputs");
 const checking=deferred(), result=deferred();
 p.handlers["reviewed-day-briefing"]=()=>{checking.resolve();return result.promise;};
 const preview=check.listeners.click();
 await checking.promise;
 await change();
 result.resolve(plan);
 await preview;
 const clearedStatus=transcript.textContent.includes("Account setup changed. Start a fresh workflow demonstration.");
 const checksCleared=!transcript.textContent.includes("Checking current reviewed inputs…");
 const reads=p.calls.filter(q=>q.cmd==="reviewed-day-briefing").length;
 await check.listeners.click();
 process.stdout.write(JSON.stringify({retired,stale,recorded,clearedStatus,checksCleared,oldPreviewReads:
   p.calls.filter(q=>q.cmd==="reviewed-day-briefing").length-reads,busy:p.run("chatBusy")}));
""")
        self.assertEqual(row, {'retired': None, 'stale': False, 'recorded': 1,
                               'clearedStatus': True, 'checksCleared': True,
                               'oldPreviewReads': 0, 'busy': False})

    def test_local_memory_proposal_controls_require_current_setup(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const mode of ["today","date","fresh-date","late-list"]){
   const p=await boot(), held=deferred(), entered=deferred();
   const id="00000000-0000-4000-8000-000000000004", epoch="00000000-0000-4000-8000-000000000003";
   const list={status:"local-memory-list",profile:"local-user-statements-launch-v2",store_epoch:epoch,
     scope:"this-local-Imperium-state",authority:"caller-authored-context-only",world_truth:"not-verified",
     completion:"not-tracked",local_change:"none",target_id:null,retention:p.run("localMemoryRetention"),
     model_use:false,external_effects:[],records:[{id,kind:"goal",text:"Synthetic morning goal",selection_proof:"a".repeat(64)}]};
   p.handlers["local-memory-list"]=()=>mode==="late-list"?(entered.resolve(),held.promise):list;
   const change=async()=>{
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
   };
   const say=async()=>{p.get("chat-text").value="Show local memory.";await p.run("sendChat({preventDefault(){}})");};
   const transcript=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const button=label=>walk(transcript).findLast(n=>n._text===label && n.listeners.click);
   if(mode==="late-list"){
     const pending=say();
     await entered.promise;
     await change();
     held.resolve(list);
     await pending;
   }else{
     await say();
     if(mode==="today"){
       await change();
       await button("Show reviewed plan with this statement").listeners.click();
     }else{
       await button("Show a date beside this statement").listeners.click();
       const form=walk(transcript).findLast(n=>n.listeners.submit);
       walk(form).find(n=>n.type==="date").value="2030-12-03";
       walk(form).find(n=>n.type==="text").value="UTC";
       if(mode==="date")await change();
       await form.listeners.submit({preventDefault(){}});
     }
   }
   rows.push({mode,calls:p.calls.map(q=>q.cmd),show:Boolean(button("Show a date beside this statement"))});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(mode=row["mode"]):
                calls = row["calls"]
                self.assertNotIn("local-memory-plan", calls)
                self.assertEqual("local-memory-plan-on-date" in calls, row["mode"] == "fresh-date")
                self.assertEqual(row["show"], row["mode"] != "late-list")

    def test_local_window_review_refuses_apply_after_setup_but_allows_explicit_save(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const [action,label] of [["apply","Apply window for this proposal"],["save","Save window for later today"]]){
   const p=await boot();
   const id="00000000-0000-4000-8000-000000000004", epoch="00000000-0000-4000-8000-000000000003";
   const row={id,kind:"goal",text:"Synthetic morning goal",selection_proof:"a".repeat(64)};
   p.run("reviewLocalWindow("+JSON.stringify(row)+","+JSON.stringify(epoch)+")");
   const transcript=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const fields=walk(transcript).filter(n=>n.placeholder==="YYYY-MM-DDTHH:MM:00Z");
   fields[0].value="2030-12-03T09:00:00Z";
   fields[1].value="2030-12-03T10:00:00Z";
   await p.get("open-account-setup").listeners.click();
   await p.get("skip-account-setup").listeners.click();
   await walk(transcript).find(n=>n._text===label && n.listeners.click).listeners.click();
   rows.push({action,calls:p.calls.map(q=>q.cmd),text:transcript.textContent});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        apply, save = rows
        self.assertNotIn("local-memory-window-plan", apply["calls"])
        self.assertIn("Review a new work exclusion after changing account setup.", apply["text"])
        self.assertIn("planning-preference-save", save["calls"])

    def test_selected_statement_plan_discards_a_late_response_from_old_setup(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const command of ["local-memory-plan","local-memory-plan-on-date","local-memory-window-plan"]){
   const p=await boot(), entered=deferred(), held=deferred();
   const id="00000000-0000-4000-8000-000000000004", epoch="00000000-0000-4000-8000-000000000003";
   const list={status:"local-memory-list",profile:"local-user-statements-launch-v2",store_epoch:epoch,
     scope:"this-local-Imperium-state",authority:"caller-authored-context-only",world_truth:"not-verified",
     completion:"not-tracked",local_change:"none",target_id:null,retention:p.run("localMemoryRetention"),
     model_use:false,external_effects:[],records:[{id,kind:"goal",text:"Synthetic morning goal",selection_proof:"a".repeat(64)}]};
   p.handlers["local-memory-list"]=()=>list;
   p.handlers[command]=()=>{entered.resolve();return held.promise;};
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   const transcript=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const button=label=>walk(transcript).findLast(n=>n._text===label && n.listeners.click);
   const compare=async()=>{
     if(command==="local-memory-plan")return button("Show reviewed plan with this statement").listeners.click();
     const dated=command==="local-memory-plan-on-date";
     await button(dated?"Show a date beside this statement":"Review one-time work exclusion").listeners.click();
     if(dated){
       const form=walk(transcript).findLast(n=>n.listeners.submit);
       walk(form).find(n=>n.type==="date").value="2030-12-03";
       walk(form).find(n=>n.type==="text").value="UTC";
       return form.listeners.submit({preventDefault(){}});
     }
     const clocks=walk(transcript).filter(n=>n.placeholder==="YYYY-MM-DDTHH:MM:00Z");
     clocks.at(-2).value="2030-12-03T09:00:00Z";
     clocks.at(-1).value="2030-12-03T10:00:00Z";
     return button("Apply window for this proposal").listeners.click();
   };
   const unusable=()=>/selected statement or reviewed plan could not be confirmed|date or the selected statement could not be confirmed|explicit window or current plan could not be confirmed/.test(transcript.textContent);
   await say("Show local memory.");
   const work=compare();
   await entered.promise;
   await p.get("open-account-setup").listeners.click();
   await p.get("skip-account-setup").listeners.click();
   held.resolve({});
   await work;
   const stale=unusable();
   p.handlers[command]=()=>({});
   await say("Show local memory.");
   await compare();
   rows.push({command,stale,fresh:unusable(),busy:p.run("chatBusy")});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 3)
        for row in rows:
            with self.subTest(command=row['command']):
                self.assertFalse(row['stale'])
                self.assertTrue(row['fresh'])
                self.assertFalse(row['busy'])

    def test_foreground_planning_comparison_retires_on_setup_change(self):
        row = self.run_script(r"""
 const calls=[], pending=deferred(), started=deferred();
 const activity={profile:"foreground-context-v1",phase:"active",app:"Google Chrome",
   session_id:"11111111-1111-4111-8111-111111111111",sample:"foreground",reason:null,
   foreground_minutes:1,observed_minutes:1,remaining_seconds:50};
 const plan={status:"answered",tool:"day.reviewed",authority:"read-only-tools",reply:"Synthetic local plan",
   effects:[],data:{effects:[]}};
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){calls.push(q);return activity;}}}},"canvas");
 await p.get("skip-account-setup").listeners.click();
 const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
 const transcript=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
 const change=async()=>{
   await p.get("open-account-setup").listeners.click();
   await p.get("skip-account-setup").listeners.click();
 };
 const setupCard=()=>say("Watch Chrome activity for three minutes.");
 const comparison=()=>say("Show my app activity beside my plan.");
 await setupCard();
 const button=walk(transcript).find(n=>n._text==="Show activity beside my reviewed plan");
 await change();
 await button.listeners.click();
 const oldControl=calls.length;
 await setupCard();
 p.handlers["reviewed-day-plan"]=()=>{started.resolve();return pending.promise;};
 const work=comparison();
 await started.promise;
 await change();
 pending.resolve(plan);
 await work;
 const stale=transcript.textContent.includes("Synthetic local plan");
 const lateCalls=calls.length;
 await setupCard();
 p.handlers["reviewed-day-plan"]=()=>plan;
 await comparison();
 process.stdout.write(JSON.stringify({oldControl,lateCalls,stale,
   fresh:transcript.textContent.includes("Synthetic local plan"),busy:p.run("chatBusy")}));
""")
        self.assertEqual(row, {'oldControl': 1, 'lateCalls': 3, 'stale': False, 'fresh': True, 'busy': False})

    def test_pending_review_panel_retires_local_canvas_steps_on_setup_change(self):
        rows = self.run_script(r"""
 const rows=[];
 for (const [command,label] of [
    ["Who teaches my class?","Choose a course for the instructor lookup"],
    ["Help me draft an email to my professor","Choose a course for the professor email"],
    ["Who teaches my ACCT class?","Go to course choices"]]){
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     return {profile:"canvas-discover-courses-v1",origin:"https://school.example.test",
       course_clue:q.course_clue,coverage_complete:false,matches:[{course_id:"82",code:"ACCT",name:"Accounting"}]};
   }}}},"canvas");
   await p.get("skip-account-setup").listeners.click();
   const list=p.get("chat-pending-review-list");
   p.get("chat-pending-reviews").open=true;
   const say=async()=>{p.get("chat-text").value=command;await p.run("sendChat({preventDefault(){}})");};
   await say();
   const shown=()=>list.textContent.includes(label);
   const before=shown();
   await p.get("open-account-setup").listeners.click();
   await p.get("skip-account-setup").listeners.click();
   const stale=shown();
   const activity=p.get("chat-activity").textContent;
   await say();
   rows.push({command,before,stale,activity,fresh:shown()});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(command=row['command']):
                self.assertTrue(row['before'])
                self.assertFalse(row['stale'])
                self.assertEqual(row['activity'], '')
                self.assertTrue(row['fresh'])

    def test_typed_course_followup_requires_current_setup(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const request of ["Help me draft an email to my professor","Who teaches my class?"]){
   const calls=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     return {profile:"canvas-discover-courses-v1",origin:"https://school.example.test",course_clue:q.course_clue,
       coverage_complete:false,matches:[]};
   }}}},"canvas");
   await p.get("skip-account-setup").listeners.click();
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   await say(request);
   await p.get("open-account-setup").listeners.click();
   await p.get("skip-account-setup").listeners.click();
   await say("Course: ACCT");
   const staleCalls=calls.length;
   const stopped=p.get("chat-transcript").textContent.includes("Account setup changed. Start a fresh");
   await say(request);
   await say("Course: ACCT");
   rows.push({request,staleCalls,stopped,calls,busy:p.run("chatBusy")});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 2)
        for row in rows:
            with self.subTest(request=row['request']):
                self.assertEqual(row['staleCalls'], 0)
                self.assertTrue(row['stopped'])
                self.assertEqual(row['calls'], [{'course_clue': 'ACCT'}])
                self.assertFalse(row['busy'])

    def test_typed_professor_accepts_explicit_course_name_after_instructor(self):
        rows = self.run_script(r"""
 const out=[];
 for(const [request,expected,wording] of [
   ["Email my professor in Organic Chemistry class about office hours","ORGANIC CHEMISTRY"],
   ["Email my professor for the course Accounting about office hours","ACCOUNTING"],
   ["Email my professor from the Organic Chemistry class","ORGANIC CHEMISTRY"],
   ["Email my professor for an extension",null],
   ["Email my professor from my class", ""],
   ["Email my professor for the class", ""],
   ["Email my professor in the course Accounting that class moved.","ACCOUNTING","class moved."],
   ["Email my professor in the course Accounting and Finance","ACCOUNTING AND FINANCE"],
   ["Draft an email to my professor in the course Organic Chemistry with subject “Office hours” and message “Could we meet?”","ORGANIC CHEMISTRY"],
   ["Send my professor an email from ACCT 2301 that I will miss class.","ACCT 2301"],
   ["Send my accounting professor an email that I can’t make it to class next Wednesday","ACCOUNTING"],
   ["Email my professor in five minutes",null],
 ]){
   const calls=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     return {profile:"canvas-discover-courses-v1",course_clue:q.course_clue,
       origin:"https://school.example.test",coverage_complete:true,matches:[]};
   }}}},"canvas gmail");
   await p.get("skip-account-setup").listeners.click();
   p.get("chat-text").value=request;
   await p.run("sendChat({preventDefault(){}})");
   out.push({expected,queries:calls,local:p.calls.map(q=>q.cmd),wording,
     parsed:p.run("professorEmailIntent("+JSON.stringify(request)+")")?.wording,
     asksForCourse:p.get("chat-transcript").textContent.includes("Which course?")});
 }
 process.stdout.write(JSON.stringify(out));
""")
        for row in rows:
            with self.subTest(expected=row["expected"]):
                if "wording" in row:
                    self.assertEqual(row["parsed"], row["wording"])
                expected = row["expected"]
                self.assertEqual(row["queries"], [{"course_clue": expected}] if expected else [])
                if expected is not None:
                    self.assertEqual(row["local"], ["model-status"])
                if expected == "":
                    self.assertTrue(row["asksForCourse"])

    def test_plain_professor_question_opens_a_local_draft_review(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const [request,clue,topic,dictated=false] of [
   ["Ask my accounting professor if I can attend office hours","ACCOUNTING","if I can attend office hours"],
   ["Draft a follow-up email to my Accounting professor about office hours","ACCOUNTING","office hours"],
   ["Write a follow-up email to my instructor to ask whether my section has a makeup?","","whether my section has a makeup"],
   ["Draft an email to my ACCT 2301 instructor to ask about office hours","ACCT 2301","office hours"],
   ["Draft an email to my Accounting professor asking whether I can attend office hours","ACCOUNTING","whether I can attend office hours"],
   ["Could you write a follow-up email to my instructor asking about the makeup session?","","the makeup session"],
   ["Could you draft an email to my professor to ask whether my section has a makeup?","","whether my section has a makeup"],
   ["Could you ask my instructor whether the makeup session is available?","","whether the makeup session is available"],
   ["Ask my ACCT 2301 instructor about office hours","ACCT 2301","office hours",true],
 ]){
   const queries=[],gmail=[];
   const origin="https://school.example.test";
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     queries.push(q);
     if(q.course_clue)return {profile:"canvas-discover-courses-v1",course_clue:q.course_clue,origin,
       coverage_complete:false,matches:[{course_id:"82",code:"ACCT 2301",name:"Accounting"}]};
     if(q.syllabus_course_id)return {profile:"canvas-discover-syllabus-v1",origin,course_id:"82",
       contacts:[],resource_sha256:"e".repeat(64),draft_ticket:"c".repeat(32),omitted_contacts:0,
       teachers:[{name:"Instructor",address:"teacher@example.test",section_id:"3"}],student_sections:["3"]};
     if(q.message_body)return {profile:"canvas-local-professor-draft-v1",to:"teacher@example.test",course_id:"82",
       subject:q.message_subject,body:q.message_body};
   }},gmailAction:{postMessage(q){gmail.push(q);}}}},"canvas gmail");
   await p.get("skip-account-setup").listeners.click();
   p.run("document").createElement=tagName=>Object.assign(new El(),{tagName});
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   if(dictated){
     const id="00000000-0000-4000-8000-000000000027";
     p.get("asr-file").files=[{name:"synthetic.wav",size:100,arrayBuffer:async()=>new Uint8Array(100).buffer}];
     p.handlers["asr-prepare"]=()=>({status:"asr-prepared",id,epoch:7});
     p.handlers["audio-binary"]=()=>({status:"asr-transcript",id,epoch:7,text:request});
     p.run("chooseASR()");await p.run("confirmASR()");
     if(queries.length || gmail.length || p.get("chat-text").value!==request)throw Error("Transcript skipped local input review");
     await p.run("sendChat({preventDefault(){}})");
   }else await say(request);
   const literal=JSON.stringify(request);
   const intent=p.run("professorEmailIntent("+literal+",{allowQuestion:true})");
   if(p.run("professorEmailIntent("+literal+")"))throw Error("The local-only wording leaked into the shared default parser");
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const asksForCourse=chat.textContent.includes("Which course?");
   let enteredBody;
   if(clue){
     await say("Choose Canvas course ID 82");
     const teacher=walk(chat).find(n=>n.listeners.click&&n._text?.startsWith("Draft to Instructor"));
     if(!teacher)throw Error('teacher'+" missing "+chat.textContent+" "+JSON.stringify(queries));
     await teacher.listeners.click();
     const editor=walk(chat).find(n=>n.tagName?.toLowerCase()==="textarea");
     if(!editor)throw Error("The local draft editor is missing");
     enteredBody=editor.value;
     await say("Tell them: Could I come to office hours?");
     const review=walk(chat).find(n=>n.listeners.click&&n._text==="Review local draft");
     if(!review)throw Error('review'+" missing "+chat.textContent+" "+JSON.stringify(queries));
     await review.listeners.click();
   }
   rows.push({clue,topic,intent,queries,gmail,dictated,local:p.calls.map(q=>q.cmd),asksForCourse,enteredBody});
 }
 process.stdout.write(JSON.stringify(rows));
""", synthetic_audio=True)
        for row in rows:
            with self.subTest(topic=row["topic"]):
                self.assertEqual(row["intent"], {
                    "clue": row["clue"], "wording": "", "draftOnly": True, "topic": row["topic"],
                })
                if row["clue"]:
                    self.assertEqual(row["queries"][:2], [{"course_clue": row["clue"]}, {"syllabus_course_id": "82"}])
                    self.assertEqual(len(row["queries"]), 3)
                    self.assertTrue(row["queries"][2]["draft_local_only"])
                    self.assertEqual(row["queries"][2]["message_body"], "Could I come to office hours?")
                    self.assertEqual(row["enteredBody"], "")
                else:
                    self.assertEqual(row["queries"], [])
                self.assertEqual(row["gmail"], [])
                expected_commands = ["model-status", "asr-prepare", "audio-binary"] if row["dictated"] else ["model-status"]
                self.assertEqual([cmd for cmd in row["local"] if cmd != "asr-cancel"], expected_commands)
                self.assertEqual(row["asksForCourse"], not row["clue"])

    def test_gmail_thread_preview_withholds_choices_for_identical_headers(self):
        result = self.run_script(r"""
 const calls=[];
 const header={internal_date:"2030-03-10T15:00:00+00:00",from_header:"Teacher",subject_header:"Office hours"};
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
   calls.push(q);
   return {profile:"gmail-inbox-header-preview-v1",account_label:"student@example.test",
     rows:[header,header],thread_ticket:"a".repeat(32),usable_complete:false};
 }}}},"gmail-inbox");
 await p.get("skip-account-setup").listeners.click();
 p.get("chat-text").value="Preview Gmail inbox for thread review.";
 await p.run("sendChat({preventDefault(){}})");
 const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
 process.stdout.write(JSON.stringify({calls,text:chat.textContent,
   buttons:walk(chat).filter(n=>n._text.startsWith("Review thread for ")&&n.listeners.click).length}));
""")
        self.assertEqual(result["calls"], [{"inbox_action":"read-for-thread"}])
        self.assertEqual(result["buttons"], 0)
        self.assertIn("Identical preview headers cannot be selected", result["text"])

    def test_gmail_thread_headers_require_current_exact_selected_preview(self):
        rows = self.run_script(r"""
 const rows=[],account="student@example.test",ticket="a".repeat(32);
 const chosen={internal_date:"2030-03-10T15:00:00+00:00",from_header:"Teacher",subject_header:"Office hours"};
 const earlier={internal_date:"2030-03-09T14:00:00+00:00",from_header:"Student",subject_header:"Previous message"};
 for(const mode of ["current","closed","rejected","account-changed","wrong-selected","body","bad-label","late-setup","setup-after"]){
   const reads=[],started=deferred(),release=deferred();
   const p=await boot({messageHandlers:{canvasAssignment:{async postMessage(q){
     reads.push(q);
     if(q.inbox_action==="read-for-thread")return {profile:"gmail-inbox-header-preview-v1",account_label:account,
       usable_complete:false,rows:[chosen],thread_ticket:ticket};
     if(q.inbox_action!=="read-thread")return null;
     if(mode==="closed")return null;
     if(mode==="rejected")throw new Error("private native failure");
     if(mode==="late-setup"){started.resolve();await release.promise;}
     return {profile:"gmail-thread-header-preview-v1",account_label:mode==="account-changed"?"other@example.test":account,
       rows:[{...earlier,mailbox_state:"sent",selected:mode==="wrong-selected"},
         {...chosen,mailbox_state:mode==="bad-label"?"UNKNOWN":"inbox",
           selected:mode!=="wrong-selected",...(mode==="body"?{body:"BODY NOT ALLOWED"}:{})}]};
   }}}},"gmail-inbox");
   await p.get("skip-account-setup").listeners.click();
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   p.get("chat-text").value="Preview Gmail inbox for thread review.";
   await p.run("sendChat({preventDefault(){}})");
   const initial=reads.slice(),option=walk(chat).find(n=>n._text.startsWith("Review thread for ")&&n._text.includes("Office hours")&&n.listeners.click);
   const pending=option.listeners.click();
   if(mode==="late-setup"){
     await started.promise;
     await p.get("open-account-setup").listeners.click();
     release.resolve();
   }
   await pending;
   if(mode==="setup-after")await p.get("open-account-setup").listeners.click();
   rows.push({mode,initial,reads:reads.filter(q=>!q.cancel),text:chat.textContent,commands:p.calls.map(q=>q.cmd)});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(mode=row["mode"]):
                self.assertEqual(row["initial"], [{"inbox_action":"read-for-thread"}])
                self.assertEqual(row["reads"], row["initial"] +
                                 [{"inbox_action":"read-thread","thread_ticket":"a"*32,"thread_index":0}])
                self.assertEqual(row["commands"], ["model-status"])
                self.assertEqual("Selected Gmail thread" in row["text"], row["mode"] == "current")
                self.assertNotIn("BODY NOT ALLOWED", row["text"])
                if row["mode"] == "current":
                    self.assertIn("Gmail Sent", row["text"])
                    self.assertIn("Gmail Inbox", row["text"])
                self.assertNotIn("private native failure", row["text"])
                if row["mode"] == "rejected":
                    self.assertIn("Start a fresh inbox preview", row["text"])

    def test_gmail_thread_can_be_selected_by_one_exact_current_sender(self):
        rows = self.run_script(r"""
 const account="student@example.test", ticket="f".repeat(32), rows=[];
 const selected={internal_date:"2030-03-10T15:00:00+00:00",from_header:"Instructor <teacher@example.test>",subject_header:"Office hours"};
 for(const mode of ["current","ambiguous","plain-preview","retired","spent"]){
   const native=[];
   const first={...selected,from_header:mode==="ambiguous"?"Teacher <teacher@example.test>":"Other <other@example.test>",subject_header:"Other topic"};
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     native.push(q);
     if(q.inbox_action==="read-for-thread"||q.inbox_action==="read")
       return {profile:"gmail-inbox-header-preview-v1",account_label:account,
         rows:[first,selected],usable_complete:false,...(mode==="plain-preview"?{}:{thread_ticket:ticket})};
     if(q.inbox_action==="read-thread")return {profile:"gmail-thread-header-preview-v1",account_label:account,
       rows:[{...selected,mailbox_state:"inbox",selected:true}]};
   }}}},"gmail-inbox");
   await p.get("skip-account-setup").listeners.click();
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   await say(mode==="plain-preview"?"Preview Gmail inbox":"Preview Gmail inbox for thread review");
   if(mode==="retired"){await p.get("open-account-setup").listeners.click();await p.get("skip-account-setup").listeners.click();}
   await say("Review Gmail thread from: teacher@example.test");
   if(mode==="spent")await say("Review Gmail thread from: teacher@example.test");
   rows.push({mode,native,commands:p.calls.map(q=>q.cmd),text:p.get("chat-transcript").textContent});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(mode=row["mode"]):
                self.assertEqual(row["commands"], ["model-status"])
                expected = [{"inbox_action": "read" if row["mode"] == "plain-preview" else "read-for-thread"}]
                if row["mode"] in ("current", "spent"):
                    expected.append({"inbox_action": "read-thread", "thread_ticket": "f" * 32, "thread_index": 1})
                    self.assertIn("Selected Gmail thread", row["text"])
                if row["mode"] == "ambiguous":
                    self.assertIn("More than one header matches", row["text"])
                elif row["mode"] == "spent":
                    self.assertIn("Review a fresh Gmail thread preview", row["text"])
                self.assertEqual(row["native"], expected)

    def test_gmail_preview_exact_sender_does_not_match_names_or_subjects(self):
        results = self.run_script(r"""
 const account="student@example.test";
 const at="2030-03-10T15:00:00+00:00";
 const items=[
   {from_header:"Tutor <person@example.test>",subject_header:"Exact match",internal_date:at},
   {from_header:"person@example.test <other@example.test>",subject_header:"Name only",internal_date:at},
   {from_header:"PERSON@EXAMPLE.TEST",subject_header:"Local differs",internal_date:at},
   {from_header:"person@EXAMPLE.TEST",subject_header:"Domain case match",internal_date:at},
   {from_header:"other@example.test",subject_header:"person@example.test",internal_date:at},
 ];
 const results=[];
 for(const mode of ["active","retired","invalid","malformed","quoted"]){
   const native=[];
   const malformed={from_header:"A, B <person@example.test>",subject_header:"Ambiguous",internal_date:at};
   const quoted=[
     {from_header:'"Doe, Jane" <person@example.test>',subject_header:"Quoted match",internal_date:at},
     {from_header:'"Pretend <person@example.test>" <other@example.test>',subject_header:"Lookalike quote",internal_date:at},
     {from_header:'Group: "Doe, Jane" <person@example.test>;',subject_header:"Group",internal_date:at},
     {from_header:'"Unclosed name <person@example.test>',subject_header:"Unclosed",internal_date:at},
   ];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     native.push(q);
     return {profile:"gmail-inbox-header-preview-v1",account_label:account,rows:mode==="malformed"?[malformed]:mode==="quoted"?quoted:items,usable_complete:false};
   }}}},"gmail-inbox");
   await p.get("skip-account-setup").listeners.click();
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   await say("Preview Gmail inbox");
   if(mode==="retired"){await p.get("open-account-setup").listeners.click();await p.get("skip-account-setup").listeners.click();}
   const chat=p.get("chat-transcript");
   const before=native.length;
   await say("Find in Gmail preview from: "+(mode==="invalid"?"person..bad@example.test":"person@example.test"));
   const latest=chat.children[chat.children.length-1];
   results.push({mode,before,after:native.length,commands:p.calls.map(q=>q.cmd),text:latest.textContent});
 }
 process.stdout.write(JSON.stringify(results));
""")
        for result in results:
            with self.subTest(mode=result["mode"]):
                self.assertEqual(result["before"], result["after"])
                self.assertEqual(result["commands"], ["model-status"])
                if result["mode"] == "active":
                    self.assertIn("Exact match", result["text"])
                    self.assertIn("Domain case match", result["text"])
                    self.assertNotIn("Name only", result["text"])
                    self.assertNotIn("Local differs", result["text"])
                    self.assertIn("2 of 5 returned headers", result["text"])
                elif result["mode"] == "quoted":
                    self.assertIn("Quoted match", result["text"])
                    self.assertIn("1 of 4 returned headers", result["text"])
                    for false_match in ("Lookalike quote", "Group", "Unclosed"):
                        self.assertNotIn(false_match, result["text"])
                elif result["mode"] == "retired":
                    self.assertIn("Review a Gmail inbox or label preview first", result["text"])
                elif result["mode"] == "invalid":
                    self.assertIn("Use one complete sender address", result["text"])
                else:
                    self.assertIn("No matching From header", result["text"])

    def test_gmail_followup_native_preview_is_exact_explicit_and_edit_bound(self):
        rows = self.run_script(r"""
 const account="reader@example.test", ticket="a".repeat(32), rows=[];
 for(const mode of ["exact","edited","retired","invalid","declined","absent"]){
   const native=[], started=deferred(), released=deferred();
   const selected={internal_date:"2030-03-10T15:00:00+00:00",from_header:"Student",subject_header:"Office hours"};
   const p=await boot({messageHandlers:{canvasAssignment:{async postMessage(q){
     native.push(q);
     if(q.inbox_action==="read-sent-for-thread")return {profile:"gmail-sent-header-preview-v1",account_label:account,
       rows:[selected],thread_ticket:ticket,usable_complete:false};
     if(q.inbox_action==="read-thread")return {profile:"gmail-thread-header-preview-v1",account_label:account,
       rows:[{...selected,mailbox_state:"sent",selected:true}]};
     if(q.cancel_gmail_followup_local_preview)return null;
     if(q.gmail_followup_local_preview){
       if(mode==="edited"||mode==="retired"){started.resolve();await released.promise;}
       return {profile:"gmail-followup-local-native-preview-v1",status:mode==="declined"?"closed":"viewed"};
     }
     throw Error("unexpected "+JSON.stringify(q));
   }}}},"gmail-inbox");
   await p.get("skip-account-setup").listeners.click();
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   await say("Preview Gmail Sent for thread review");
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   await walk(chat).find(n=>n._text.startsWith("Review thread for ")&&n.listeners.click).listeners.click();
   if(mode!=="absent"){
     await say("Draft a follow-up for this Gmail thread.");
     const body=walk(chat).find(n=>n.maxLength===512);
     body.value="  <literal>.\nNext line.  ";
     if(mode!=="invalid")await say("Follow-up recipient: someone@example.test");
   }
   const before=native.length;
   const action=say("Preview my local Gmail follow-up draft in the native app.");
   if(mode==="retired"||mode==="edited"){
     await started.promise;
     if(mode==="retired")await p.get("open-account-setup").listeners.click();
     else{
       const body=walk(chat).find(n=>n.maxLength===512);
       body.value="Changed.";body.listeners.input();
     }
     released.resolve();
   }
   await action;
   rows.push({mode,before,native:native.filter(q=>!q.cancel),commands:p.calls.map(q=>q.cmd),text:chat.textContent});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(mode=row["mode"]):
                self.assertEqual(row["commands"], ["model-status"])
                self.assertEqual(row["before"], 2)
                active = row["mode"] not in ("invalid", "absent")
                canceled = row["mode"] in ("edited", "retired")
                self.assertEqual(len(row["native"]), 2 + int(active) + int(canceled))
                if active:
                    self.assertEqual(row["native"][2], {"gmail_followup_local_preview": {
                        "to": "someone@example.test", "subject": "Re: Office hours",
                        "body": "  <literal>.\nNext line.  "}, "preview_id": 1})
                if canceled:
                    self.assertEqual(row["native"][3], {"cancel_gmail_followup_local_preview": 1})
                self.assertEqual("Local preview closed." in row["text"], row["mode"] in ("exact", "declined"))

    def test_gmail_followup_local_review_displays_exact_bytes_and_retires_on_edit(self):
        rows = self.run_script(r"""
 const account="reader@example.test", ticket="a".repeat(32), rows=[];
 for(const mode of ["ready","edit","unset","bad-recipient","too-large","retired","whitespace"]){
   const native=[];
   const selected={internal_date:"2030-03-10T15:00:00+00:00",from_header:"Student",subject_header:"Office hours"};
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     native.push(q);
     if(q.inbox_action==="read-sent-for-thread")return {profile:"gmail-sent-header-preview-v1",account_label:account,
       rows:[selected],thread_ticket:ticket,usable_complete:false};
     if(q.inbox_action==="read-thread")return {profile:"gmail-thread-header-preview-v1",account_label:account,
       rows:[{...selected,mailbox_state:"sent",selected:true}]};
     throw Error("unexpected "+JSON.stringify(q));
   }}}},"gmail-inbox");
   await p.get("skip-account-setup").listeners.click();
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   await say("Preview Gmail Sent for thread review");
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   await walk(chat).find(n=>n._text.startsWith("Review thread for ")&&n.listeners.click).listeners.click();
   await say("Draft a follow-up for this Gmail thread: <literal>.\nNext line.");
   const body=walk(chat).find(n=>n.maxLength===512);
   const recipient=walk(chat).find(n=>n.type==="email"&&n.maxLength===254);
   if(mode!=="unset")recipient.value=mode==="bad-recipient"?"Name <someone@example.test>":"Someone@EXAMPLE.test";
   if(mode==="too-large")body.value="界".repeat(171);
   if(mode==="whitespace")body.value="  Exact body.  ";
   const before=native.length;
   await say("Review my local Gmail follow-up draft.");
   const reviewed=chat.textContent;
   if(mode==="edit"){
     body.value="Changed.";
     body.listeners.input?.();
   }
   if(mode==="retired")await p.get("open-account-setup").listeners.click();
   rows.push({mode,before,after:native.length,commands:p.calls.map(q=>q.cmd),reviewed,text:chat.textContent});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(mode=row["mode"]):
                self.assertEqual(row["before"], row["after"])
                self.assertEqual(row["commands"], ["model-status"])
                if row["mode"] in ("ready", "edit", "retired"):
                    for literal in ("Someone@EXAMPLE.test", "Re: Office hours", "<literal>.\nNext line."):
                        self.assertIn(literal, row["reviewed"])
                        if row["mode"] != "ready":
                            self.assertNotIn(literal if literal != "Re: Office hours" else "<literal>.", row["text"])
                elif row["mode"] in ("unset", "bad-recipient"):
                    self.assertIn("Enter one complete recipient address", row["reviewed"])
                elif row["mode"] == "too-large":
                    self.assertIn("512 UTF-8 bytes", row["reviewed"])
                elif row["mode"] == "whitespace":
                    self.assertIn("  Exact body.  ", row["reviewed"])

    def test_gmail_followup_sender_check_is_separate_explicit_and_current(self):
        rows = self.run_script(r"""
 const account="reader@example.test", sender="sender@example.test", ticket="a".repeat(32), rows=[];
 for(const mode of ["standalone","workspace","ungranted","retired","unconfigured","both","expired","invalid-status"]){
   const native=[],entered=deferred(),release=deferred(), workspace=["workspace","ungranted","both"].includes(mode);
   const selected={internal_date:"2030-03-10T15:00:00+00:00",from_header:"Student",subject_header:"Office hours"};
   const p=await boot({messageHandlers:{canvasAssignment:{async postMessage(q){
     native.push(q);
     if(q.inbox_action==="read-sent-for-thread")return {profile:"gmail-sent-header-preview-v1",account_label:account,
       rows:[selected],thread_ticket:ticket,usable_complete:false};
     if(q.inbox_action==="read-thread")return {profile:"gmail-thread-header-preview-v1",account_label:account,
       rows:[{...selected,mailbox_state:"sent",selected:true}]};
     if(q.workspace_action==="status")return {phase:"connected",email:sender,generation:3,
       requested_purposes:["gmail-inbox","gmail-send"],
       granted_purposes:mode==="ungranted"?["gmail-inbox"]:["gmail-inbox","gmail-send"]};
     if(q.gmail_action==="followup-sender-status"){
       if(mode==="retired"){entered.resolve();await release.promise;}
       const value={profile:"gmail-followup-sender-status-v1",phase:mode==="expired"?"expired":"connected",
         generation:7,email:mode==="expired"?null:sender};
       return mode==="invalid-status"?{...value,private_field:"PRIVATE VALUE"}:value;
     }
     throw Error("unexpected "+JSON.stringify(q));
   }}}}, workspace?"gmail-inbox google-workspace workspace-gmail-inbox workspace-gmail-send"+(mode==="both"?" gmail":""):
       mode==="unconfigured"?"gmail-inbox":"gmail-inbox gmail");
   await p.get("skip-account-setup").listeners.click();
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   await say("Preview Gmail Sent for thread review");
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   await walk(chat).find(n=>n._text.startsWith("Review thread for ")&&n.listeners.click).listeners.click();
   await say("Draft a follow-up for this Gmail thread: Hello.");
   const choices=walk(chat).filter(n=>/^Check (?:standalone |Workspace )?Gmail sending account$/.test(n._text));
   const before=native.slice();
   for(const choice of choices){
     const pending=choice.listeners.click();
     if(mode==="retired"){await entered.promise;await p.get("open-account-setup").listeners.click();release.resolve();}
     await pending;
   }
   rows.push({mode,choices:choices.map(n=>n._text),before,native,commands:p.calls.map(q=>q.cmd),text:chat.textContent});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(mode=row["mode"]):
                self.assertEqual(row["commands"], ["model-status"])
                self.assertEqual(row["before"], [{"inbox_action": "read-sent-for-thread"},
                    {"inbox_action": "read-thread", "thread_ticket": "a" * 32, "thread_index": 0}])
                expected = {
                    "both": ["Check standalone Gmail sending account", "Check Workspace Gmail sending account"],
                    "unconfigured": [],
                }.get(row["mode"], ["Check Gmail sending account"])
                self.assertEqual(row["choices"], expected)
                if row["mode"] == "both":
                    status = [{"gmail_action": "followup-sender-status"}, {"workspace_action": "status"}]
                elif row["mode"] in ("workspace", "ungranted"):
                    status = [{"workspace_action": "status"}]
                else:
                    status = [{"gmail_action": "followup-sender-status"}] if expected else []
                self.assertEqual([call for call in row["native"] if not call.get("cancel")], row["before"] + status)
                sending = row["mode"] in ("standalone", "workspace", "both")
                self.assertEqual("Gmail sending access granted" in row["text"] or "Gmail sender is" in row["text"], sending)
                if row["mode"] == "ungranted":
                    self.assertIn("Gmail sending access was not granted", row["text"])
                if row["mode"] in ("retired", "expired", "invalid-status"):
                    self.assertNotIn("sender@example.test", row["text"])
                if row["mode"] == "expired":
                    self.assertIn("Gmail sending is expired", row["text"])
                if row["mode"] == "invalid-status":
                    self.assertIn("Gmail sending account could not be confirmed", row["text"])
                    self.assertNotIn("PRIVATE VALUE", row["text"])

    def test_gmail_followup_recipient_requires_explicit_address_and_current_draft(self):
        rows = self.run_script(r"""
 const account="student@example.test", ticket="f".repeat(32), rows=[];
 for(const mode of ["current","invalid","missing-draft","retired","expired"]){
   const native=[];
   const selected={internal_date:"2030-03-10T15:00:00+00:00",from_header:"Untrusted <untrusted@example.test>",subject_header:"Office hours"};
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     native.push(q);
     if(q.inbox_action==="read-for-thread")return {profile:"gmail-inbox-header-preview-v1",account_label:account,
       rows:[selected],thread_ticket:ticket,usable_complete:false};
     if(q.inbox_action==="read-thread")return {profile:"gmail-thread-header-preview-v1",account_label:account,
       rows:[{...selected,mailbox_state:"sent",selected:true}]};
   }}}},"gmail-inbox");
   await p.get("skip-account-setup").listeners.click();
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   await say("Preview Gmail inbox for thread review");
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   await walk(chat).find(n=>n._text.startsWith("Review thread for ")&&n.listeners.click).listeners.click();
   if(mode!=="missing-draft")await say("Draft a follow-up for this Gmail thread.");
   const to=()=>walk(chat).find(n=>n.type==="email"&&n.maxLength===254);
   const first=to()?.value ?? null, before=native.length;
   if(mode==="retired"){await p.get("open-account-setup").listeners.click();await p.get("skip-account-setup").listeners.click();}
   if(mode==="expired")p.run('Date=class extends Date{static now(){return new this().getTime()+120001;}}');
   await say("Follow-up recipient: "+(mode==="invalid"?"Bad Name <bad@example.test>":"MyContact@EXAMPLE.test"));
   const kept=to()?.value ?? null, after=native.length;
   if(mode==="current")await p.get("open-account-setup").listeners.click();
   rows.push({mode,first,kept,before,after,cleared:to()?.value ?? null,commands:p.calls.map(q=>q.cmd),text:chat.textContent});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(mode=row["mode"]):
                self.assertEqual(row["before"], row["after"])
                self.assertEqual(row["commands"], ["model-status"])
                self.assertEqual(row["first"], None if row["mode"] == "missing-draft" else "")
                if row["mode"] == "current":
                    self.assertEqual(row["kept"], "MyContact@EXAMPLE.test")
                    self.assertIsNone(row["cleared"])
                elif row["mode"] in ("invalid", "expired"):
                    self.assertEqual(row["kept"], "")
                else:
                    self.assertIsNone(row["kept"])

    def test_gmail_followup_draft_requires_a_current_sent_anchor(self):
        rows = self.run_script(r"""
 const account="student@example.test", ticket="f".repeat(32), samples=[];
 for(const mode of ["current","missing","inbox","retired","expired","no-subject","oversized","reopened","discard","transcript"]){
   const native=[];
   const subject=mode==="no-subject"?null:"Office hours <keep literal>";
   const selected={internal_date:"2030-03-10T15:00:00+00:00",from_header:"Some sender",subject_header:subject};
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     native.push(q);
     if(q.inbox_action==="read-for-thread")return {profile:"gmail-inbox-header-preview-v1",account_label:account,
       rows:[selected],thread_ticket:ticket,usable_complete:false};
     if(q.inbox_action==="read-thread")return {profile:"gmail-thread-header-preview-v1",account_label:account,
       rows:[{...selected,mailbox_state:mode==="inbox"?"inbox":"sent",selected:true}]};
   }}}},"gmail-inbox");
   await p.get("skip-account-setup").listeners.click();
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   await say("Preview Gmail inbox for thread review");
   const chat=p.get("chat-transcript"), walk=n=>[n,...n.children.flatMap(walk)];
   if(mode!=="missing")await walk(chat).find(n=>n._text.startsWith("Review thread for ")&&n.listeners.click).listeners.click();
   if(mode==="expired")p.run('Date=class extends Date{static now(){return new this().getTime()+120001;}}');
   const before=native.length;
   const body=mode==="oversized"?"界".repeat(171):"Thanks for your time.\nI am following up.";
   const message="Draft a follow-up for this Gmail thread: "+body;
   if(mode==="transcript"){
     const id="00000000-0000-4000-8000-000000000027";
     p.get("asr-file").files=[{name:"synthetic.wav",size:100,arrayBuffer:async()=>new Uint8Array(100).buffer}];
     p.handlers["asr-prepare"]=()=>({status:"asr-prepared",id,epoch:7});
     p.handlers["audio-binary"]=()=>({status:"asr-transcript",id,epoch:7,text:message});
     p.run("chooseASR()");await p.run("confirmASR()");
     if(p.get("chat-text").value!==message || native.length!==before ||
         walk(chat).some(n=>n.maxLength===512))throw Error("Draft transcript bypassed local review");
     await p.run("sendChat({preventDefault(){}})");
   }else await say(message);
   const fields=()=>walk(chat).filter(n=>n.maxLength===120||n.maxLength===512);
   const values=()=>fields().map(n=>n.value);
   if(mode==="reopened"){
     fields()[1].value="Edited draft wording";
     await say("Draft a follow-up for this Gmail thread.");
   }
   const draft=values();
   if(mode==="retired")await p.get("open-account-setup").listeners.click();
   if(mode==="discard")await walk(chat).find(n=>n._text==="Discard local draft").listeners.click();
   samples.push({mode,before,after:native.length,commands:p.calls.map(q=>q.cmd),draft,afterRetire:values(),text:chat.textContent});
 }
 process.stdout.write(JSON.stringify(samples));
""", synthetic_audio=True)
        for row in rows:
            with self.subTest(mode=row["mode"]):
                self.assertEqual(row["before"], row["after"])
                commands = ["model-status"]
                if row["mode"] == "transcript":
                    commands += ["asr-prepare", "audio-binary"]
                self.assertEqual([cmd for cmd in row["commands"] if cmd != "asr-cancel"], commands)
                if row["mode"] in ("current", "retired", "no-subject", "reopened", "discard", "transcript"):
                    self.assertEqual(row["draft"], [
                        "" if row["mode"] == "no-subject" else "Re: Office hours <keep literal>",
                        "Edited draft wording" if row["mode"] == "reopened" else "Thanks for your time.\nI am following up.",
                    ])
                    if row["mode"] == "current":
                        self.assertIn("Enter a recipient", row["text"])
                else:
                    self.assertEqual(row["draft"], [])
                if row["mode"] in ("retired", "discard"):
                    self.assertEqual(row["afterRetire"], [])
                    self.assertNotIn("Thanks for your time", row["text"])
                if row["mode"] == "inbox":
                    self.assertIn("Choose a Gmail Sent header", row["text"])
                if row["mode"] == "oversized":
                    self.assertIn("up to 512 UTF-8 bytes", row["text"])

    def test_gmail_reply_check_uses_only_current_approved_thread_headers(self):
        rows = self.run_script(r"""
 const account="student@example.test", ticket="a".repeat(32), observed=[];
 for(const mode of ["later","tied","earlier","inbox-anchor","retired","retired-after","expired","unselected",
   "exact-later","exact-wrong","exact-tied","exact-invalid","exact-transcript"]){
   const native=[], chosen={internal_date:"2030-03-10T15:00:00+00:00",from_header:"Student",subject_header:"Office hours"};
   const anchor={...chosen,mailbox_state:mode==="inbox-anchor"?"inbox":"sent",selected:true};
   const candidate={...chosen,internal_date:["later","exact-later","exact-wrong","exact-transcript"].includes(mode)?"2030-03-10T15:00:01+00:00":
     mode==="earlier"?"2030-03-10T14:59:59+00:00":chosen.internal_date,
     from_header:mode==="exact-wrong"?"teacher@example.test <someone@example.test>":"Teacher <teacher@EXAMPLE.test>",
     mailbox_state:"inbox",selected:false};
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     native.push(q);
     if(q.inbox_action==="read-for-thread")return {profile:"gmail-inbox-header-preview-v1",account_label:account,
       rows:[chosen],thread_ticket:ticket,usable_complete:false};
     if(q.inbox_action==="read-thread")return {profile:"gmail-thread-header-preview-v1",account_label:account,
       rows:mode==="earlier"?[candidate,anchor]:[anchor,candidate]};
   }}}},"gmail-inbox");
   await p.get("skip-account-setup").listeners.click();
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   await say("Preview Gmail inbox for thread review");
   const chat=p.get("chat-transcript"), walk=n=>[n,...n.children.flatMap(walk)];
   if(mode!=="unselected")await walk(chat).find(n=>n._text.startsWith("Review thread for ")&&n.listeners.click).listeners.click();
   if(mode==="retired"){await p.get("open-account-setup").listeners.click();await p.get("skip-account-setup").listeners.click();}
   if(mode==="expired")p.run('Date=class extends Date{static now(){return new this().getTime()+120001;}}');
   const before=native.length;
   if(mode.startsWith("exact-")){
     const address=mode==="exact-invalid"?"bad..address@example.test":"teacher@example.test";
     const wording="Check this Gmail thread for a reply from: "+address;
     if(mode==="exact-transcript"){
       const id="00000000-0000-4000-8000-000000000027";
       p.get("asr-file").files=[{name:"synthetic.wav",size:100,arrayBuffer:async()=>new Uint8Array(100).buffer}];
       p.handlers["asr-prepare"]=()=>({status:"asr-prepared",id,epoch:7});
       p.handlers["audio-binary"]=()=>({status:"asr-transcript",id,epoch:7,text:wording});
       p.run("chooseASR()");await p.run("confirmASR()");
       if(native.length!==before||p.get("chat-text").value!==wording)throw Error("Transcript bypassed review");
       await p.run("sendChat({preventDefault(){}})");
     }else await say(wording);
   }else await say("Check this Gmail thread for a reply.");
   const beforeRetirement=chat.textContent;
   if(mode==="retired-after") {
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
     await say("Check this Gmail thread for a reply.");
   }
   observed.push({mode,before,after:native.length,beforeRetirement,commands:p.calls.map(q=>q.cmd),text:chat.textContent});
 }
 process.stdout.write(JSON.stringify(observed));
""", synthetic_audio=True)
        for row in rows:
            with self.subTest(mode=row["mode"]):
                self.assertEqual(row["before"], row["after"])
                commands = ["model-status"]
                if row["mode"] == "exact-transcript":
                    commands += ["asr-prepare", "audio-binary"]
                self.assertEqual([cmd for cmd in row["commands"] if cmd != "asr-cancel"], commands)
                if row["mode"] == "later":
                    self.assertIn("1 later Gmail Inbox header", row["text"])
                    self.assertIn("cannot confirm who replied", row["text"])
                elif row["mode"] in ("tied", "earlier"):
                    self.assertIn("No later Gmail Inbox headers in this preview", row["text"])
                    self.assertIn("cannot confirm whether a reply arrived", row["text"])
                elif row["mode"] == "inbox-anchor":
                    self.assertIn("Choose a Gmail Sent header as the anchor", row["text"])
                elif row["mode"] in ("exact-later", "exact-transcript"):
                    self.assertIn("1 later Gmail Inbox header matches that From address", row["text"])
                    self.assertIn("cannot confirm who replied", row["text"])
                elif row["mode"] in ("exact-wrong", "exact-tied"):
                    self.assertIn("No later Gmail Inbox header matches that From address", row["text"])
                    self.assertIn("cannot confirm whether a reply arrived", row["text"])
                elif row["mode"] == "exact-invalid":
                    self.assertIn("Use one complete sender address", row["text"])
                else:
                    self.assertIn("Review a current Gmail thread first", row["text"])
                    if row["mode"] == "retired-after":
                        self.assertIn("Gmail thread reply check", row["beforeRetirement"])
                        self.assertNotIn("Gmail thread reply check", row["text"])

    def test_gmail_sent_thread_preview_accepts_only_the_requested_folder(self):
        rows = self.run_script(r"""
 const account="student@example.test", roles=["standalone","workspace","wrong-folder"], observed=[];
 for(const role of roles){
   const native=[],workspace=role==="workspace",valid=role!=="wrong-folder";
   const selected={internal_date:"2030-03-10T15:00:00+00:00",from_header:"Student",subject_header:"Office hours"};
   const view={profile:valid?"gmail-sent-header-preview-v1":"gmail-inbox-header-preview-v1", account_label:account,
       rows:[selected],thread_ticket:"f".repeat(32),usable_complete:false};
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     native.push(q);
     if(q.workspace_action==="status") return {phase:"connected",email:account,generation:5,
       granted_purposes:["gmail-inbox"],requested_purposes:["gmail-inbox"]};
     if(q.inbox_action==="read-sent-for-thread"||q.workspace_action==="preview-sent-thread")return view;
     if(q.inbox_action==="read-thread")return {profile:"gmail-thread-header-preview-v1",account_label:account,
       rows:[{...selected,mailbox_state:"sent",selected:true}]};
     throw new Error("wrong Gmail action");
   }}}}, workspace?"google-workspace workspace-gmail-inbox":"gmail-inbox");
   await p.get("skip-account-setup").listeners.click();
   p.get("chat-text").value="Preview Gmail Sent for thread review.";
   await p.run("sendChat({preventDefault(){}})");
   const chat=p.get("chat-transcript"), walk=n=>[n,...n.children.flatMap(walk)];
   const first=native.slice();
   if(workspace)await walk(chat).find(n=>n._text==="Review Gmail Sent for a thread").listeners.click();
   const choice=walk(chat).find(n=>n._text.startsWith("Review thread for ")&&n._text.includes("Office hours"));
   const before=native.slice();
   if(choice)await choice.listeners.click();
   observed.push({role,first,before,native,valid,choice:Boolean(choice),text:chat.textContent,
     localCommands:p.calls.map(q=>q.cmd)});
 }
 process.stdout.write(JSON.stringify(observed));
""")
        for row in rows:
            with self.subTest(role=row["role"]):
                workspace = row["role"] == "workspace"
                first = ([{"workspace_action": "status"}] if workspace else
                         [{"inbox_action": "read-sent-for-thread"}])
                before = first + ([{"workspace_action": "preview-sent-thread", "workspace_generation": 5,
                                    "workspace_account": "student@example.test"}] if workspace else [])
                self.assertEqual(row["first"], first)
                self.assertEqual(row["before"], before)
                self.assertEqual(row["choice"], row["valid"])
                self.assertEqual(row["native"], before + ([{"inbox_action": "read-thread",
                    "thread_ticket": "f" * 32, "thread_index": 0}] if row["valid"] else []))
                self.assertEqual("Selected Gmail thread" in row["text"], row["valid"])
                self.assertEqual(row["localCommands"], ["model-status"])
                if row["valid"]:
                    self.assertIn("Gmail Sent preview", row["text"])
                    self.assertIn("reply meaning and sender identity are unverified", row["text"])

    def test_local_professor_course_prompt_accepts_a_direct_course_reply(self):
        rows = self.run_script(r"""
 const rows=[],origin="https://school.example.test";
 for(const mode of ["current","bare-code","spoken-code","setup","standalone","standalone-code","unrelated"]){
   const calls=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(q.course_clue)return {profile:"canvas-discover-courses-v1",origin,course_clue:q.course_clue,
       coverage_complete:false,matches:[{course_id:"82",code:"ACCT 2301",name:"Accounting"}]};
     if(q.syllabus_course_id)return {profile:"canvas-discover-syllabus-v1",origin,course_id:"82",contacts:[],
       resource_sha256:"a".repeat(64),draft_ticket:"b".repeat(32),student_sections:["7"],
       teachers:[{name:"Synthetic Instructor",address:"instructor@example.test",section_id:"7"}]};
   }}}},"canvas");
   await p.get("skip-account-setup").listeners.click();
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   if(!mode.startsWith("standalone"))await say("Draft an email to my professor asking whether I can attend office hours.");
   const before=calls.length;
   if(mode==="setup"){
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
   }
   const wording={current:"The course is ACCT 2301.", "bare-code":"ACCT 2301.",
     "spoken-code":"It’s ACCT 2301.", "standalone-code":"I'm in ACCT 2301.", unrelated:"It is tomorrow."};
   if(mode==="spoken-code"){
     const id="00000000-0000-4000-8000-000000000027";
     p.get("asr-file").files=[{name:"synthetic.wav",size:100,arrayBuffer:async()=>new Uint8Array(100).buffer}];
     p.handlers["asr-prepare"]=()=>({status:"asr-prepared",id,epoch:7});
     p.handlers["audio-binary"]=()=>({status:"asr-transcript",id,epoch:7,text:wording[mode]});
     p.run("chooseASR()");await p.run("confirmASR()");
     if(calls.length||p.get("chat-text").value!==wording[mode])throw Error("Course transcript bypassed composer review");
     await p.run("sendChat({preventDefault(){}})");
   } else await say(wording[mode]||"My course is Accounting.");
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   await walk(chat).find(n=>n._text==="ACCT 2301 · Accounting"&&n.listeners.click)?.listeners.click();
   await walk(chat).find(n=>n._text==="Draft to Synthetic Instructor <instructor@example.test> · Section 7"&&n.listeners.click)?.listeners.click();
   const subjects=walk(chat).filter(n=>n.maxLength===120).map(n=>n.value);
   rows.push({mode,before,calls:calls.filter(q=>!q.cancel),subjects,text:chat.textContent});
 }
 process.stdout.write(JSON.stringify(rows));
""", synthetic_audio=True)
        for row in rows:
            with self.subTest(mode=row["mode"]):
                current = row["mode"] in ("current", "bare-code", "spoken-code")
                self.assertEqual(row["before"], 0)
                self.assertEqual(row["calls"],
                                 [{"course_clue": "ACCT 2301"}, {"syllabus_course_id": "82"}] if current else [])
                self.assertEqual(row["subjects"], ["whether I can attend office hours"] if current else [])

    def test_typed_professor_lookup_discards_course_or_syllabus_from_old_setup(self):
        rows = self.run_script(r"""
 const rows=[];
 const origin="https://school.example.test";
 for (const followup of [false,true]) for (const boundary of ["courses","choice","syllabus","recipient","draft","draft-result","refresh"]) {
   const calls=[], gmail=[], pending=deferred(), started=deferred();
   const syllabus={profile:"canvas-discover-syllabus-v1",origin,course_id:"82",contacts:[],
     draft_ticket:"d".repeat(32),resource_sha256:"a".repeat(64),omitted_contacts:0,student_sections:["3"],
     teachers:[{name:"Synthetic instructor",section_id:"3",address:"teacher@example.test"}]};
   let defer=boundary==="courses";
   const course=q=>({profile:"canvas-discover-courses-v1",origin,course_clue:q.course_clue,
     coverage_complete:false,matches:[{course_id:"82",code:"ACCT",name:"Accounting"}]});
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(defer && (q.course_clue || q.syllabus_course_id || q.message_body || q.refresh_professor_ticket)) {defer=false;started.resolve(q);return pending.promise;}
     return q.course_clue ? course(q) : syllabus;
   }},gmailAction:{postMessage(q){gmail.push(q);}}}},"canvas gmail");
   await p.get("skip-account-setup").listeners.click();
   const transcript=p.get("chat-transcript"), walk=n=>[n,...n.children.flatMap(walk)];
   const choose=()=>walk(transcript).findLast(n=>n._text==="ACCT · Accounting" && n.listeners.click);
   const say=()=>{p.get("chat-text").value=followup ? "Draft a follow-up email to my ACCT professor about Office hours." :
     "Draft an email to my ACCT professor about Office hours.";
     return p.run("sendChat({preventDefault(){}})");};
   const change=async()=>{
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
   };
   let work=say();
   if(boundary!=="courses"){
     await work;
     if(boundary==="choice"){
       await change();
       await choose().listeners.click();
     }else if(boundary==="syllabus"){
       defer=true;
       work=choose().listeners.click();
     }else{
       await choose().listeners.click();
       const button=prefix=>walk(transcript).findLast(n=>n._text.startsWith(prefix) && n.listeners.click);
       const recipient=button("Draft to Synthetic instructor");
       if(boundary==="recipient"){
         await change();
         await recipient.listeners.click();
       }else{
         await recipient.listeners.click();
         const field=walk(transcript).find(n=>n.maxLength===512);
         field.value="Please meet Thursday.";
         if(boundary==="draft"){
           await change();
           await button("Review local draft").listeners.click();
         }else{
           defer=true;
           if(boundary==="refresh"){
             p.get("chat-text").value="Refresh Canvas instructor records";
             work=p.run("sendChat({preventDefault(){}})");
           }else work=button("Review local draft").listeners.click();
         }
       }
     }
   }
   if(["courses","syllabus","draft-result","refresh"].includes(boundary)){
     const q=await started.promise;
     await change();
     pending.resolve(q.message_body ? {profile:"canvas-local-professor-draft-v1",to:"teacher@example.test",
       course_id:"82",body:q.message_body,subject:q.message_subject} :
       q.refresh_professor_ticket ? {...syllabus,draft_ticket:"e".repeat(32)} :
       q.course_clue ? course(q) : syllabus);
     await work;
   }
   const stale=transcript.textContent;
   const requests=calls.filter(q=>q.syllabus_course_id).length;
   await say();
   await choose().listeners.click();
   rows.push({boundary,followup,gmail,stale,requests,fresh:transcript.textContent,busy:p.run("chatBusy"),
     writes:calls.filter(q=>q.message_body).length});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 14)
        for row in rows:
            with self.subTest(boundary=row["boundary"], followup=row["followup"]):
                self.assertEqual(row["gmail"], [])
                if row['boundary'] in ('courses', 'choice', 'syllabus'):
                    self.assertNotIn('Synthetic instructor', row['stale'])
                if row['boundary'] == 'courses':
                    self.assertNotIn('ACCT · Accounting', row['stale'])
                if row['boundary'] == 'recipient':
                    self.assertNotIn('Email draft', row['stale'])
                if row['boundary'] in ('draft', 'draft-result', 'refresh'):
                    self.assertIn('Reuse wording in a new local draft', row['stale'])
                    self.assertNotIn('Local email draft', row['stale'])
                self.assertEqual(row['requests'], int(row['boundary'] in ('syllabus', 'recipient', 'draft', 'draft-result', 'refresh')))
                self.assertEqual(row['writes'], int(row['boundary'] == 'draft-result'))
                self.assertIn('Synthetic instructor', row['fresh'])
                self.assertFalse(row['busy'])

    def test_canvas_course_discovery_shows_one_reported_course_period_before_selection(self):
        row = self.run_script(r"""
 const calls=[],origin="https://school.example.test";
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
   calls.push(q);
   if(q.course_clue)return {profile:"canvas-discover-courses-v1",origin,course_clue:"ACCT",
     coverage_complete:false,matches:[{course_id:"82",code:"ACCT 2301",name:"Accounting",
       course_dates:{start:"2030-01-14T15:00:00Z",end:"2030-05-18T14:00:00Z"}}]};
   return null;
 }}}},"canvas");
 await p.get("skip-account-setup").listeners.click();
 const transcript=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
 p.get("chat-text").value="Draft an email to my ACCT professor about office hours";
 await p.run("sendChat({preventDefault(){}})");
 const control=walk(transcript).find(n=>n._text==="ACCT 2301 · Accounting"&&n.listeners.click);
 const before=calls.slice(),text=transcript.textContent;
 await control?.listeners.click();
 process.stdout.write(JSON.stringify({control:!!control,before,calls,text}));
""")
        self.assertTrue(row["control"])
        self.assertEqual(row["before"], [{"course_clue": "ACCT"}])
        self.assertEqual(row["calls"], row["before"] + [{"syllabus_course_id": "82"}])
        self.assertIn("Canvas reported course dates 2030-01-14 to 2030-05-18 (UTC)", row["text"])
        self.assertNotIn("Current term", row["text"])

    def test_professor_term_evidence_follows_only_the_selected_course(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const mode of ["selected","wrong-course","wrong-school","changed-setup"]){
   const calls=[],origin="https://school.example.test";
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(q.course_clue)return {profile:"canvas-discover-courses-v1",origin,course_clue:"ACCT",
       coverage_complete:false,matches:[
       {course_id:"82",code:"ACCT 2301",name:"Accounting",course_dates:{start:"2029-01-14T15:00:00Z",end:"2029-05-18T14:00:00Z"}},
       {course_id:"83",code:"ACCT 2301",name:"Accounting",course_dates:{start:"2030-08-12T15:00:00Z",end:"2030-12-10T14:00:00Z"}}]};
     if(q.syllabus_course_id)return {profile:"canvas-discover-syllabus-v1",origin:mode==="wrong-school"?"https://other.example.test":origin,
       course_id:mode==="wrong-course"?"82":"83",contacts:[],resource_sha256:"e".repeat(64),draft_ticket:"c".repeat(32),
       teachers:[{name:"Instructor",address:"teacher@example.test",section_id:"3"}],student_sections:["3"]};
     if(q.message_body)return {profile:"canvas-local-professor-draft-v1",to:"teacher@example.test",course_id:"83",
       subject:q.message_subject,body:q.message_body};
   }}}},"canvas");
   await p.get("skip-account-setup").listeners.click();
   const say=async value=>{p.get("chat-text").value=value;await p.run("sendChat({preventDefault(){}})");};
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const choose=prefix=>walk(chat).findLast(n=>n.listeners.click&&n._text?.startsWith(prefix));
   await say("Draft an email to my ACCT professor with subject “Office hours” and message “Could we meet?”");
   await say("Choose Canvas course ID 83");
   const teacher=choose("Draft to Instructor");
   const beforeInstructor=calls.slice();
   if(mode==="changed-setup")await p.get("open-account-setup").listeners.click();
   await teacher?.listeners.click();
   const review=choose("Review local draft");
   const draft=review?.parent?.textContent||"";
   await review?.listeners.click();
   const source=chat.children.find(n=>n.textContent.startsWith("Syllabus addresses"))?.textContent||"";
   rows.push({mode,beforeInstructor,draft,source,calls});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        period = "Canvas reported course dates 2030-08-12 to 2030-12-10 (UTC)"
        for row in rows:
            with self.subTest(mode=row["mode"]):
                mode = row["mode"]
                expected = [{"course_clue": "ACCT"}, {"syllabus_course_id": "83"}]
                self.assertEqual(row["beforeInstructor"], expected)
                self.assertEqual(period in row["source"], mode in ("selected", "changed-setup"))
                self.assertEqual(period in row["draft"], mode == "selected")
                self.assertNotIn("2029-01-14", row["draft"] + row["source"])
                self.assertNotIn("Current term", row["draft"] + row["source"])
                if mode == "selected":
                    self.assertEqual(row["calls"][:2], expected)
                    self.assertEqual(row["calls"][2]["draft_ticket"], "c"*32)
                    self.assertIs(row["calls"][2]["draft_local_only"], True)
                    self.assertNotIn("course_dates", row["calls"][2])
                else:
                    self.assertEqual(row["calls"], expected)

    def test_canvas_course_discovery_explains_one_page_coverage(self):
        row = self.run_script(r"""
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request);
   return {profile:"canvas-discover-courses-v1",course_clue:request.course_clue,
     origin:"https://school.example.test",coverage_complete:false,matches:[]};
 }}}},"canvas");
 p.get("chat-text").value="Email my ACCT professor that I missed class";
 await p.run("sendChat({preventDefault(){}})");
 process.stdout.write(JSON.stringify({calls,text:p.get("chat-transcript").textContent}));
""")
        self.assertEqual(row['calls'], [{'course_clue': 'ACCT'}])
        self.assertIn('Only one Canvas course page was checked', row['text'])
        self.assertIn('No matching course appeared', row['text'])

    def test_canvas_connection_options_expire_after_account_setup_changes(self):
        row = self.run_script(r"""
 const p=await boot();
 const pending=deferred(), started=deferred();
 const options={status:"canvas-connection-options",profile:"native-canvas-connection-options-v1",
   canvas_origin:"https://school.example.test",browser_reader:"configured",api_connection:"publisher-configured"};
 const say=()=>{
   p.get("chat-text").value="Connect Canvas";
   return p.run("sendChat({preventDefault(){}})");
 };
 const change=async()=>{
   await p.get("open-account-setup").listeners.click();
   await p.get("skip-account-setup").listeners.click();
 };
 const transcript=p.get("chat-transcript"), walk=n=>[n,...n.children.flatMap(walk)];
 const count=()=>transcript.children.filter(n=>n.textContent.includes("Configured Canvas site:")).length;
 const button=()=>walk(transcript).findLast(n=>n._text==="Review selected-page permissions" && n.listeners.click);
 p.handlers["canvas-connection-options"]=()=>options;
 await say();
 const old=button();
 await change();
 await old.listeners.click();
 const before=p.calls.filter(q=>q.cmd==="browser-read-status").length;
 p.handlers["canvas-connection-options"]=()=>{started.resolve();return pending.promise;};
 const opening=say();
 await started.promise;
 await change();
 pending.resolve(options);
 await opening;
 const late=count();
 p.handlers["canvas-connection-options"]=()=>options;
 await say();
 await button().listeners.click();
 process.stdout.write(JSON.stringify({late,fresh:count(),before,
   statusReads:p.calls.filter(q=>q.cmd==="browser-read-status").length}));
""")
        self.assertEqual(row, {'late': 1, 'fresh': 2, 'before': 0, 'statusReads': 1})

    def test_canvas_connection_options_offer_only_the_selected_native_school(self):
        rows = self.run_script(r"""
 const out=[],origin="https://school.example.test";
 for (const mode of ["fresh","setup-stale","wrong-school","unconfigured","browser-only"]) {
   const calls=[];
   const bridge={messageHandlers:{canvasAssignment:{postMessage(query){
     calls.push(query);
     return {profile:"canvas-connection-message-v1",message:"Review closed."};
   }}}};
   const p=await boot(mode==="browser-only"?null:bridge, "canvas");
   p.handlers["canvas-connection-options"]=()=>({status:"canvas-connection-options",profile:"native-canvas-connection-options-v1",
     canvas_origin:mode==="unconfigured"?null:mode==="wrong-school"?"https://other.example.test":origin,
     browser_reader:"unavailable",api_connection:mode==="unconfigured"?"not-configured":"publisher-configured"});
   await p.get("skip-account-setup").listeners.click();
   p.get("chat-text").value="Show Canvas connection options";
   await p.run("sendChat({preventDefault(){}})");
   const transcript=p.get("chat-transcript"), walk=n=>[n,...n.children.flatMap(walk)];
   const button=walk(transcript).find(n=>n._text==="Review Canvas sign-in");
   const before=calls.length;
   if (mode==="setup-stale") {
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
   }
   if (button) {
     await button.listeners.click();
     await button.listeners.click();
   }
   out.push({mode,offered:Boolean(button),before,calls,local:p.calls.map(q=>q.cmd)});
 }
 process.stdout.write(JSON.stringify(out));
""", canvas_origin="https://school.example.test")
        self.assertEqual(len(rows), 5)
        for row in rows:
            with self.subTest(mode=row['mode']):
                self.assertEqual(row['offered'], row['mode'] in ('fresh','setup-stale'))
                self.assertEqual(row['before'], 0)
                self.assertEqual(row['calls'], [{'canvas_sign_in_origin': 'https://school.example.test'}]
                                 if row['mode'] == 'fresh' else [])
                self.assertEqual(row['local'], ['model-status', 'canvas-connection-options'])

    def test_canvas_permission_review_cannot_issue_from_previous_setup(self):
        row = self.run_script(r"""
 const p=await boot();
 const origin="https://school.example.test";
 const options={status:"canvas-connection-options",profile:"native-canvas-connection-options-v1",
   canvas_origin:origin,browser_reader:"configured",api_connection:"publisher-configured"};
 const status={status:"browser-read-consent",origin,scope:"selected-browser-text",phase:"disabled",
   generation:3,remaining_seconds:0,authority:"local-consent-only"};
 const pending=deferred(), started=deferred();
 const walk=n=>[n,...n.children.flatMap(walk)], transcript=p.get("chat-transcript");
 const button=label=>walk(transcript).findLast(n=>n._text===label && n.listeners.click);
 const change=async()=>{
   await p.get("open-account-setup").listeners.click();
   await p.get("skip-account-setup").listeners.click();
 };
 const openOptions=()=>{
   p.get("chat-text").value="Connect Canvas";
   return p.run("sendChat({preventDefault(){}})");
 };
 p.handlers["canvas-connection-options"]=()=>options;
 p.handlers["browser-read-issue"]=()=>({...status,phase:"active",generation:4,remaining_seconds:300});
 p.handlers["browser-read-status"]=()=>status;
 await openOptions();
 await button("Review selected-page permissions").listeners.click();
 const old=button("Enable for 5 minutes");
 await change();
 await old.listeners.click();
 const writes=()=>p.calls.filter(q=>q.cmd==="browser-read-issue").length;
 const staleWrites=writes();
 const displayed=()=>transcript.children.filter(n=>n.textContent.includes("Configured site: "+origin)).length;
 const initial=displayed();
 p.handlers["browser-read-status"]=()=>{started.resolve();return pending.promise;};
 await openOptions();
 const check=button("Review selected-page permissions").listeners.click();
 await started.promise;
 await change();
 pending.resolve(status);
 await check;
 const late=displayed();
 p.handlers["browser-read-status"]=()=>status;
 await openOptions();
 await button("Review selected-page permissions").listeners.click();
 await button("Enable for 5 minutes").listeners.click();
 process.stdout.write(JSON.stringify({staleWrites,initial,late,finalWrites:writes(),busy:p.run("chatBusy")}));
""")
        self.assertEqual(row, {'staleWrites': 0, 'initial': 1, 'late': 1, 'finalWrites': 1, 'busy': False})

    def test_polite_professor_cancel_clears_pending_course_without_provider_read(self):
        row = self.run_script(r"""
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){calls.push(request);}}}}, "canvas");
 p.get("chat-text").value="Help me draft an email to my professor";
 await p.run("sendChat({preventDefault(){}})");
 const pending=await p.run("Boolean(pendingProfessorCourse)");
 p.get("chat-text").value="Hey VANCE, could you please cancel my professor email request?";
 await p.run("sendChat({preventDefault(){}})");
 process.stdout.write(JSON.stringify({calls,pending,after:await p.run("Boolean(pendingProfessorCourse)"),
   text:p.get("chat-transcript").textContent}));
""")
        self.assertTrue(row['pending'])
        self.assertFalse(row['after'])
        self.assertEqual(row['calls'], [])
        self.assertIn('Email request canceled.', row['text'])

    def test_pending_professor_date_review_jumps_without_applying_the_date(self):
        rows = self.run_script(r"""
 const assert=require("node:assert/strict");
 const rows=[];
 for (const mode of ["apply","setup","edit","clear"]) {
 const calls=[],origin="https://school.example.test",day="2031-07-16";
 const events=[
   {event_id:"10",title:"Synthetic first lab",locator:"/0",start_at:day+"T14:00:00Z",end_at:day+"T15:00:00Z"},
   {event_id:"11",title:"Synthetic second lab",locator:"/1",start_at:day+"T16:00:00Z",end_at:day+"T17:00:00Z"}
 ];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
   calls.push(q);
   if(q.course_clue)return {profile:"canvas-discover-courses-v1",origin,course_clue:q.course_clue,
     matches:[{course_id:"82",code:"ACCT",name:"Accounting"}],coverage_complete:false};
   if(q.syllabus_course_id)return {profile:"canvas-discover-syllabus-v1",origin,course_id:"82",
     contacts:[],resource_sha256:"c".repeat(64),draft_ticket:"d".repeat(32),course_time_zone:"America/Chicago",
     teachers:[{name:"Fixture Instructor",section_id:"3",address:"instructor@example.test"}],student_sections:["3"]};
   if(q.calendar_day)return {profile:"canvas-course-calendar-candidates-v1",origin,course_id:"82",day,
     course_time_zone:"America/Chicago",section_id:"3",omitted_count:0,coverage_complete:false,
     resource_sha256:"b".repeat(64),candidates:events};
   return null;
 }}}},"canvas");
 p.run('Date=class extends Date {constructor(...args){super(...(args.length?args:["2031-07-15T14:00:00Z"]));}}');
 const doc=p.run("document");
 El.prototype.isConnected=true;
 El.prototype.focus=function(){doc.activeElement=this;};
 const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
 const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
 const find=(root,label)=>walk(root).find(n=>n._text.startsWith(label)&&n.listeners.click&&!n.disabled);
 await p.get("skip-account-setup").listeners.click();
 const reviewList=p.get("chat-pending-review-list");
 p.get("chat-pending-reviews").open=true;
 await say("Draft an email to my ACCT professor: I will miss class tomorrow.");
 await say("Choose Canvas course one.");
 await say("Choose Canvas instructor one.");
 await say("Check professor course date tomorrow");
 const meetingJump=find(reviewList,"Go to reviewed course meetings");
 assert.ok(meetingJump,"The currently reviewed meetings should have a Pending Reviews jump");
 const initial=JSON.stringify(calls),wording=walk(chat).find(n=>n.value==="I will miss class tomorrow.");
 assert.ok(wording);
 meetingJump.listeners.click();
 const selected=doc.activeElement;
 assert.match(selected._text,/Synthetic first lab/);
 assert.equal(wording.value,"I will miss class tomorrow.");
 let escape=false;
 chat.listeners.keydown({key:"Escape",target:selected,preventDefault(){escape=true;}});
 assert.equal(escape,true);
 assert.equal(doc.activeElement,meetingJump);
 await say("Choose professor course meeting named Synthetic second lab");
 const dateJump=find(reviewList,"Go to reviewed course date");
 assert.ok(dateJump);
 dateJump.listeners.click();
 const approval=doc.activeElement;
 assert.match(approval._text,/Use Wednesday, July 16, 2031 in draft/);
 meetingJump.listeners.click();
 assert.equal(doc.activeElement,approval);
 assert.equal(wording.value,"I will miss class tomorrow.");
 assert.equal(JSON.stringify(calls),initial);
 await say("Choose professor course meeting named Synthetic first lab");
 const replacement=find(reviewList,"Go to reviewed course date");
 assert.notEqual(replacement,dateJump);
 await approval.listeners.click();
 dateJump.listeners.click();
 assert.equal(wording.value,"I will miss class tomorrow.");
 replacement.listeners.click();
 assert.notEqual(doc.activeElement,approval);
 const current=doc.activeElement;
 if(mode==="apply"){
   await current.listeners.click();
   assert.equal(wording.value,"I will miss class Wednesday, July 16, 2031.");
 }else if(mode==="setup"){
   await p.get("open-account-setup").listeners.click();
   await p.get("skip-account-setup").listeners.click();
 }else if(mode==="edit"){
   await say("Professor draft body: I will be absent.");
 }else{
   await p.run("clearChat()");
 }
 assert.ok(!find(reviewList,"Go to reviewed course date"));
 const before=doc.activeElement,body=wording.value;
 replacement.listeners.click();
 await current.listeners.click();
 assert.equal(doc.activeElement,before);
 assert.equal(wording.value,body);
 if(mode==="edit")assert.equal(body,"I will be absent.");
 assert.equal(JSON.stringify(calls.filter(q=>!q.cancel)),initial);
 assert.equal(calls.filter(q=>q.cancel).length,mode==="clear"?1:0);
 rows.push({mode,local:p.calls.map(q=>q.cmd)});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 4)
        for row in rows:
            with self.subTest(mode=row["mode"]):
                expected = ["model-status", "chat-clear"] if row["mode"] == "clear" else ["model-status"]
                self.assertEqual(row["local"], expected)

    def test_professor_course_calendar_requires_current_exact_event_evidence(self):
        rows = self.run_script(r"""
 const rows=[], origin="https://school.example.test", day="2030-03-10";
 for(const mode of ["exact","digest-array","id-array","surrogate","timestamp-suffix","setup-change","wrong-day","missing-locator","extra-evidence"]){
   const calls=[], waited=deferred(), entered=deferred();
   const event={event_id:"10",title:"Course fixture meeting",locator:"/0",
     start_at:"2030-03-10T14:00:00Z",end_at:"2030-03-10T15:00:00Z"};
   if(mode==="id-array")event.event_id=["10"];
   if(mode==="surrogate")event.title="Malformed meeting\uD800";
   if(mode==="timestamp-suffix")event.end_at+="\n";
   if(mode==="missing-locator")delete event.locator;
   if(mode==="wrong-day")event.start_at="2030-03-10T04:00:00Z";
   const result={profile:"canvas-course-calendar-candidates-v1",origin,course_id:"82",day,
     course_time_zone:"America/Chicago",section_id:"3",omitted_count:0,coverage_complete:false,
     resource_sha256:mode==="digest-array"?["b".repeat(64)]:"b".repeat(64),candidates:[event]};
   if(mode==="extra-evidence")result.evidence="Unexpected fixture evidence";
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(q.course_clue)return {profile:"canvas-discover-courses-v1",origin,course_clue:q.course_clue,
       matches:[{course_id:"82",code:"ACCT",name:"Accounting"}],coverage_complete:false};
     if(q.syllabus_course_id)return {profile:"canvas-discover-syllabus-v1",origin,course_id:"82",
       contacts:[],resource_sha256:"c".repeat(64),draft_ticket:"d".repeat(32),course_time_zone:"America/Chicago",
       teachers:[{name:"Fixture Instructor",section_id:"3",address:"instructor@example.test"}],student_sections:["3"]};
     if(q.calendar_day){entered.resolve();return mode==="setup-change"?waited.promise:result;}
     return null;
   }}}},"canvas");
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   await say("Draft an email to my ACCT professor: I will miss the next class.");
   await say("Choose Canvas course one.");
   await say("Choose Canvas instructor one.");
   const input=walk(chat).find(n=>n.type==="date");
   input.value=day;
   const check=walk(chat).find(n=>n._text==="Check course calendar"&&n.listeners.click);
   const pending=check.listeners.click();
   await entered.promise;
   if(mode==="setup-change"){
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
     waited.resolve(result);
   }
   await pending;
   rows.push({mode,local:p.calls.map(q=>q.cmd),calls,text:chat.textContent,busy:p.run("chatBusy"),written:
     walk(chat).some(n=>n.value==="I will miss the next class.")});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 9)
        for row in rows:
            with self.subTest(mode=row["mode"]):
                calls = [c for c in row["calls"] if "cancel" not in c]
                self.assertEqual(calls, [dict(course_clue="ACCT"), dict(syllabus_course_id="82"),
                    dict(draft_ticket="d"*32, calendar_day="2030-03-10", teacher_index=0)])
                self.assertEqual("Course fixture meeting" in row["text"], row["mode"] == "exact")
                self.assertNotIn("Malformed meeting", row["text"])
                self.assertEqual(row["local"], ["model-status"])
                self.assertTrue(row["written"])
                self.assertFalse(row["busy"])

    def test_canvas_instructor_lookup_rejects_invalid_names_and_digest(self):
        rows = self.run_script(r"""
 const rows=[], origin="https://school.example.test";
 for(const mode of ["exact","unknown-name","unpaired","digest-array","extra","contradiction"]){
   const calls=[];
   const teacher={name:mode==="unknown-name"?"":"Fixture Instructor",section_id:"3",matches_section:true};
   if(mode==="unpaired")teacher.name="Invalid name\uD800";
   if(mode==="extra")teacher.address="Should stay private";
   if(mode==="contradiction")teacher.section_id=null;
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(q.course_clue)return {profile:"canvas-discover-courses-v1",origin,course_clue:q.course_clue,
       matches:[{course_id:"82",code:"ACCT",name:"Accounting"}],coverage_complete:false};
     return {profile:"canvas-instructor-names-v1",origin,course_id:"82",
       resource_sha256:mode==="digest-array"?["b".repeat(64)]:"b".repeat(64),teachers:[teacher]};
   }}}},"canvas");
   const say=async text=>{p.get("chat-text").value=text;return p.run("sendChat({preventDefault(){}})");};
   await say("Who teaches my ACCT class?");
   await say("Choose Canvas course one.");
   const text=p.get("chat-transcript").textContent;
   rows.push({mode,calls,text,busy:p.run("chatBusy"),local:p.calls.map(q=>q.cmd)});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 6)
        for row in rows:
            with self.subTest(mode=row["mode"]):
                valid = row["mode"] in ("exact", "unknown-name")
                self.assertEqual(row["calls"], [{"course_clue":"ACCT"}, {"syllabus_course_id":"82","instructor_only":True}])
                self.assertEqual("Matches one of your returned sections" in row["text"], valid)
                self.assertEqual("The instructor records were unavailable or canceled." in row["text"], not valid)
                self.assertEqual("Name unavailable" in row["text"], row["mode"] == "unknown-name")
                self.assertNotIn("Invalid name", row["text"])
                self.assertNotIn("Should stay private", row["text"])
                self.assertNotIn("Draft to", row["text"])
                self.assertEqual(row["local"], ["model-status"])
                self.assertFalse(row["busy"])

    def test_professor_rejects_invalid_syllabus_evidence_before_offering_a_recipient(self):
        rows = self.run_script(r"""
 const rows=[], origin="https://school.example.test", address="instructor@example.test";
 const held="Unreviewed evidence canary";
 for(const mode of ["exact","null-address","contact-excerpt","contact-line","teacher-name","teacher-address",
     "teacher-section","section-array","ticket-array","digest-array","unavailable-conflict"]){
   const calls=[];
   const contact={address,line:2,excerpt:"Contact "+address};
   const teacher={name:"Fixture Instructor",address,section_id:"3"};
   const syllabus={profile:"canvas-discover-syllabus-v1",origin,course_id:"82",contacts:[contact],teachers:[teacher],
     student_sections:["3"],draft_ticket:"a".repeat(32),resource_sha256:"b".repeat(64),omitted_contacts:0};
   if(mode==="null-address")teacher.address=null;
   if(mode==="contact-excerpt")contact.excerpt=held;
   if(mode==="contact-line")contact.line="2";
   if(mode==="teacher-name")teacher.name=held+"\uD800";
   if(mode==="teacher-address")teacher.address=held+"@example.test";
   if(mode==="teacher-section")teacher.section_id=["3"];
   if(mode==="section-array")syllabus.student_sections=[["3"]];
   if(mode==="ticket-array")syllabus.draft_ticket=[syllabus.draft_ticket];
   if(mode==="digest-array")syllabus.resource_sha256=[syllabus.resource_sha256];
   if(mode==="unavailable-conflict")syllabus.syllabus_unavailable=true;
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(q.course_clue)return {profile:"canvas-discover-courses-v1",origin,course_clue:q.course_clue,
       matches:[{course_id:"82",code:"ACCT",name:"Accounting"}],coverage_complete:false};
     if(q.syllabus_course_id)return syllabus;
     return null;
   }}}},"canvas gmail");
   p.get("chat-text").value="Draft an email to my ACCT professor: I will be late.";
   await p.run("sendChat({preventDefault(){}})");
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   await walk(chat).find(n=>n.textContent==="ACCT · Accounting"&&n.listeners.click).listeners.click();
   rows.push({mode,calls,text:chat.textContent,busy:p.run("chatBusy"),draft:
     walk(chat).some(n=>n._text.startsWith("Draft to Fixture Instructor")&&n.listeners.click)});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 11)
        for row in rows:
            with self.subTest(mode=row["mode"]):
                valid = row["mode"] in ("exact", "null-address")
                self.assertEqual(row["calls"], [{"course_clue":"ACCT"}, {"syllabus_course_id":"82"}])
                self.assertEqual(row["draft"], row["mode"] == "exact")
                self.assertEqual("Syllabus addresses" in row["text"], valid)
                self.assertEqual("Find Canvas courses again" in row["text"], not valid)
                self.assertNotIn("Unreviewed evidence canary", row["text"])
                self.assertFalse(row["busy"])

    def test_canvas_course_choices_require_the_configured_school_before_review(self):
        rows = self.run_script(r"""
 const rows=[], school="https://school.example.test";
 for(const mode of ["exact","foreign","malformed","missing"]){
   const calls=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(!q.course_clue)return null;
     const origin=mode==="foreign"?"https://other.example.test":mode==="malformed"?school+"/courses":school;
     return {profile:"canvas-discover-courses-v1",course_clue:q.course_clue,
       ...(mode==="missing"?{}:{origin}),
       matches:[{course_id:"82",code:"ACCT 2301",name:"Synthetic accounting"}],coverage_complete:false};
   }}}},"canvas");
   p.get("chat-text").value="Email my ACCT professor that I will be late";
   await p.run("sendChat({preventDefault(){}})");
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const course=walk(chat).find(n=>n.textContent==="ACCT 2301 · Synthetic accounting"&&n.listeners.click);
   const retry=walk(chat).find(n=>n.textContent==="Find Canvas courses again"&&n.listeners.click);
   if(course)await course.listeners.click();
   rows.push({mode,calls,course:Boolean(course),retry:Boolean(retry),text:chat.textContent});
 }
 process.stdout.write(JSON.stringify(rows));
""", canvas_origin="https://school.example.test")
        self.assertEqual(len(rows), 4)
        for row in rows:
            with self.subTest(mode=row["mode"]):
                exact = row["mode"] == "exact"
                self.assertEqual(row["calls"][0], {"course_clue":"ACCT"})
                self.assertEqual(len(row["calls"]), 2 if exact else 1)
                if exact:
                    self.assertEqual(row["calls"][1], {"syllabus_course_id":"82"})
                self.assertEqual(row["course"], exact)
                self.assertEqual(row["retry"], not exact)
                self.assertEqual("Synthetic accounting" in row["text"], exact)

    def test_scoped_browser_preview_checks_the_reviewed_origin_before_showing_text(self):
        rows = self.run_script(r"""
 const rows=[], origin="https://class.example.test", id="12345678-1234-4234-8234-123456789012";
 for(const [mode,url] of [
  ["exact",origin+"/notes"],["foreign","https://other.example.test/notes"],["query",origin+"/notes?synthetic=1"],
  ["scheme","http://class.example.test/notes"],["credential","https://fixture@class.example.test/notes"]]){
   const p=await boot({messageHandlers:{canvasAssignment:{}}},"browser-test");
   p.handlers["browser-read-status"]=()=>({status:"browser-read-consent",scope:"selected-browser-text",
     authority:"local-consent-only",phase:"active",origin,generation:7,remaining_seconds:30});
   p.handlers["browser-read-preview-status"]=()=>({status:"browser-selection-readiness-v1",origin,generation:7,ready:true});
   p.handlers["browser-selection-pending-current"]=()=>({status:"browser-selection-preview",authority:"preview-only",id,
     packet:{version:1,kind:"browser-selection",authority:"read-only-source",page:"unverified",
       source:{url,tab_id:1,received_at_ms:1,document_id:"synthetic"},text:"Synthetic selected text"}});
   await p.get("skip-account-setup").listeners.click();
   p.get("chat-text").value="Show browser text permission";
   await p.run("sendChat({preventDefault(){}})");
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   await p.timers.at(-1)();
   const review=walk(chat).find(n=>n._text==="Review waiting selection"&&n.listeners.click);
   await review.listeners.click();
   rows.push({mode,text:chat.textContent,offered:walk(chat).some(n=>n._text==="Use selected text"&&n.listeners.click),
      calls:p.calls.filter(q=>q.cmd.startsWith("browser-"))});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 5)
        for row in rows:
            with self.subTest(mode=row['mode']):
                exact = row['mode'] == 'exact'
                self.assertEqual(row['offered'], exact)
                self.assertEqual('Synthetic selected text' in row['text'], exact)
                self.assertEqual(row['calls'], [
                    dict(cmd='browser-read-status'),
                    dict(cmd='browser-read-preview-status', origin='https://class.example.test', generation=7),
                    dict(cmd='browser-selection-pending-current', origin='https://class.example.test', generation=7),
                ])

    def test_professor_browser_fallback_rechecks_current_site_consent_before_preview(self):
        rows = self.run_script(r"""
 const rows=[], origin="https://class.example.test", id="12345678-1234-4234-8234-123456789012";
 for(const mode of ["exact","inactive","foreign","prior-setup"]){
   const native=[], pending=deferred(), started=deferred();
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     native.push(q);
     if(q.course_clue)return {profile:"canvas-discover-courses-v1",origin,course_clue:q.course_clue,matches:[],coverage_complete:false};
     return null;
   }}}},"canvas browser-test");
   const consent={status:"browser-read-consent",scope:"selected-browser-text",authority:"local-consent-only",
     phase:mode==="inactive"?"expired":"active",origin,generation:7,remaining_seconds:mode==="inactive"?0:30};
   p.handlers["browser-read-status"]=()=>{started.resolve();return mode==="prior-setup"?pending.promise:consent;};
   const preview={status:"browser-selection-preview",authority:"preview-only",id,
     packet:{version:1,kind:"browser-selection",authority:"read-only-source",page:"unverified",
       source:{url:(mode==="foreign"?"https://other.example.test":origin)+"/notes",tab_id:1,received_at_ms:1,document_id:"fixture"},
       text:"Synthetic instructor contact"}};
   p.handlers["browser-selection-pending"]=()=>{started.resolve();return preview;};
   p.handlers["browser-selection-pending-current"]=()=>preview;
   await p.get("skip-account-setup").listeners.click();
   p.get("chat-text").value="Email my ACCT professor";
   await p.run("sendChat({preventDefault(){}})");
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const fallback=walk(chat).find(n=>n._text==="Review selected browser text instead"&&n.listeners.click);
   const review=fallback.listeners.click();
   await started.promise;
   if(mode==="prior-setup"){
     await p.get("open-account-setup").listeners.click();
     pending.resolve(consent);
   }
   await review;
   rows.push({mode,native,text:chat.textContent,offered:walk(chat).some(n=>n._text==="Use selected text"&&n.listeners.click),
      calls:p.calls.filter(q=>q.cmd.startsWith("browser-"))});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 4)
        for row in rows:
            with self.subTest(mode=row['mode']):
                exact = row['mode'] == 'exact'
                self.assertEqual(row['offered'], exact)
                self.assertEqual('Synthetic instructor contact' in row['text'], exact)
                self.assertEqual(row['native'], [dict(course_clue='ACCT'),dict(cancel=True)])
                calls = [dict(cmd='browser-read-status')]
                if row['mode'] in ('exact', 'foreign'):
                    calls.append(dict(cmd='browser-selection-pending-current', origin='https://class.example.test', generation=7))
                self.assertEqual(row['calls'], calls)

    def test_professor_browser_fallback_can_reopen_only_the_observed_permission(self):
        rows = self.run_script(r"""
 const rows=[], origin="https://class.example.test", foreign="https://other.example.test";
 for (const mode of ["expired","disabled","revoked","closed","clock-refused","foreign","malformed","setup","cleared","unconfigured"]){
   const native=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){native.push(q);return null;}}}},
     mode==="unconfigured"?"":"gmail browser-test");
   await p.get("skip-account-setup").listeners.click();
   let requested=0;
   const statuses=["expired","disabled","revoked","closed","clock-refused"];
   p.handlers["browser-read-status"]=()=>({status:"browser-read-consent",scope:"selected-browser-text",
     authority:mode==="malformed"?"other":"local-consent-only",
     phase:statuses.includes(mode)?mode:"expired",origin:++requested>1&&mode==="foreign"?foreign:origin,
     generation:7,remaining_seconds:0});
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const button=label=>walk(chat).findLast(n=>n._text===label&&n.listeners.click&&!n.disabled);
   p.get("chat-text").value="Email my ACCT professor with subject “Office hours” and message “Could we meet?”";
   await p.run("sendChat({preventDefault(){}})");
   await button("Review selected browser text instead")?.listeners.click();
   const recovery=button("Review browser text permission");
   if(mode==="setup")await p.get("open-account-setup").listeners.click();
   if(mode==="cleared")await p.run("clearChat()");
   const before=p.calls.filter(q=>q.cmd.startsWith("browser-"));
   await recovery?.listeners.click();
   const after=p.calls.filter(q=>q.cmd.startsWith("browser-"));
   rows.push({mode,offered:!!recovery,before,after,native,text:chat.textContent,enabled:!!button("Enable for 5 minutes")});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(mode=row["mode"]):
                mode = row["mode"]
                can_recover = mode in ("expired", "disabled", "revoked", "foreign", "setup", "cleared")
                opened = mode in ("expired", "disabled", "revoked")
                self.assertEqual(row["offered"], can_recover)
                self.assertEqual(row["enabled"], opened)
                self.assertEqual("Configured site: https://class.example.test" in row["text"], opened)
                self.assertNotIn("https://other.example.test", row["text"])
                status = {"cmd": "browser-read-status"}
                expected = [status] if opened or mode == "foreign" else []
                self.assertEqual(row["after"], row["before"] + expected)
                self.assertEqual(row["native"], [{"cancel": True}] if mode == "cleared" else [])

    def test_browser_preview_drops_result_after_observed_scope_expiry(self):
        rows = self.run_script(r"""
 const rows=[], origin="https://class.example.test", id="12345678-1234-4234-8234-123456789012";
 for(const [entry,expire] of [["readiness",false],["readiness",true],["professor",false],["professor",true]]){
   const held=deferred(),started=deferred();
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     if(q.course_clue)return {profile:"canvas-discover-courses-v1",origin,course_clue:q.course_clue,matches:[],coverage_complete:false};
     return null;
   }}}},"canvas browser-test");
   p.run("Date.now=()=>1000");
   p.handlers["browser-read-status"]=()=>({status:"browser-read-consent",scope:"selected-browser-text",
     authority:"local-consent-only",phase:"active",origin,generation:7,remaining_seconds:30});
   p.handlers["browser-read-preview-status"]=()=>({status:"browser-selection-readiness-v1",origin,generation:7,ready:true});
   p.handlers["browser-selection-pending-current"]=()=>{started.resolve();return held.promise;};
   await p.get("skip-account-setup").listeners.click();
   p.get("chat-text").value=entry==="readiness"?"Show browser text permission":"Email my ACCT professor";
   await p.run("sendChat({preventDefault(){}})");
   const expiry=entry==="readiness"?p.timers.at(-2):null;
   if(entry==="readiness")await p.timers.at(-1)();
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const label=entry==="readiness"?"Review waiting selection":"Review selected browser text instead";
   const button=walk(chat).find(n=>n._text===label&&n.listeners.click);
   const pending=button.listeners.click();
   await started.promise;
   if(expire){
     p.run("Date.now=()=>31000");
     if(expiry)expiry();
   }
   held.resolve({status:"browser-selection-preview",authority:"preview-only",id,
     packet:{version:1,kind:"browser-selection",authority:"read-only-source",page:"unverified",
       source:{url:origin+"/notes",tab_id:1,received_at_ms:1,document_id:"fixture"},text:"Synthetic contact source"}});
   await pending;
   rows.push({entry,expire,shown:chat.textContent.includes("Synthetic contact source"),busy:p.run("chatBusy"),
      called:p.calls.filter(q=>q.cmd==="browser-selection-pending-current").length});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 4)
        for row in rows:
            with self.subTest(entry=row['entry'],expire=row['expire']):
                self.assertEqual(row['shown'], not row['expire'])
                self.assertEqual(row['called'], 1)
                self.assertFalse(row['busy'])

    def test_unconfigured_canvas_browser_fallback_keeps_authored_subject_and_body(self):
        rows = self.run_script(r"""
 const rows=[],origin="https://school.example.test";
 for(const mode of ["authored","edited","empty","replaced"]){
   const calls=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){calls.push(q);return null;}}}},
     "gmail browser-test");
   p.handlers["browser-read-status"]=()=>({status:"browser-read-consent",scope:"selected-browser-text",
     authority:"local-consent-only",phase:"expired",origin,generation:7,remaining_seconds:0});
   await p.get("skip-account-setup").listeners.click();
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const button=(label)=>walk(chat).findLast(n=>n._text===label&&n.listeners.click);
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   const written="Email my ACCT professor with subject “Office hours” and message “Can we meet?”";
   await say(mode==="empty"?"Email my ACCT professor":written);
   const fallback=button("Review selected browser text instead");
   const before=p.calls.slice();
   if(mode==="edited")p.get("chat-text").value="Unsubmitted new wording";
   if(mode==="replaced")await say("Email my ACCT professor with subject “Class time” and message “When should I arrive?”");
   const choice=mode==="replaced"?button("Review selected browser text instead"):fallback;
   if(mode==="replaced")await fallback.listeners.click();
   await choice.listeners.click();
   const kept=p.run("setAsideProfessorWording");
   const keptText=kept?kept.card.textContent:"";
   const resume=button("Review kept professor wording");
   await resume?.listeners.click();
   const recovered=chat.children.find(n=>n.textContent.startsWith("Kept professor wording"))?.textContent||"";
   const requests=p.calls.slice(before.length);
   rows.push({mode,offered:!!fallback,kept:!!kept,keptText,recovered,requests,calls,
     course:p.run("pendingProfessorCourse"),composer:p.get("chat-text").value});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(mode=row["mode"]):
                mode = row["mode"]
                self.assertTrue(row["offered"])
                self.assertEqual(row["kept"], mode != "empty")
                self.assertEqual(row["calls"], [])
                self.assertEqual(row["requests"], [{"cmd":"browser-read-status"}])
                if mode == "replaced":
                    self.assertIn("Class time", row["keptText"])
                    self.assertNotIn("Office hours", row["keptText"])
                elif mode != "empty":
                    self.assertIn("Office hours", row["keptText"])
                self.assertIsNone(row["course"])
                if mode == "replaced":
                    self.assertIn("When should I arrive?", row["recovered"])
                    self.assertNotIn("Can we meet?", row["recovered"])
                elif mode != "empty":
                    self.assertIn("Can we meet?", row["recovered"])
                if mode == "edited":
                    self.assertEqual(row["composer"], "Unsubmitted new wording")

    def test_unconfigured_canvas_does_not_overwrite_kept_wording_without_choice(self):
        rows = self.run_script(r"""
 const rows=[];
 for (const mode of ["replace","keep","stale","setup","cleared"]){
   const calls=[],origin="https://school.example.test";
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){calls.push(q);return null;}}}},
     "gmail browser-test");
   p.handlers["browser-read-status"]=()=>({status:"browser-read-consent",scope:"selected-browser-text",
     authority:"local-consent-only",phase:"expired",origin,generation:7,remaining_seconds:0});
   await p.get("skip-account-setup").listeners.click();
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const button=label=>walk(chat).findLast(n=>n._text===label&&n.listeners.click);
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   await say("Email my ACCT professor with subject “First draft” and message “Old wording”");
   await button("Review selected browser text instead").listeners.click();
   const previous=button("Review kept professor wording");
   await say("Email my ACCT professor with subject “Second draft” and message “New wording”");
   await button("Review selected browser text instead").listeners.click();
   const replacement=button("Keep the new wording instead");
   const before=chat.textContent;
   if(mode==="stale")await say("Email my ACCT professor with subject “Third draft” and message “Another request”");
   if(mode==="setup")await p.get("open-account-setup").listeners.click();
   if(mode==="cleared")await p.run("clearChat()");
   if(mode!=="keep")await replacement?.listeners.click();
   if(mode==="replace")await previous.listeners.click();
   await button("Review kept professor wording")?.listeners.click();
   const saved=chat.children.filter(n=>n.textContent.startsWith("Kept professor wording")).map(n=>n.textContent);
   rows.push({mode,replace:!!replacement,before,saved,calls,local:p.calls.filter(q=>q.cmd==="browser-read-status")});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(mode=row["mode"]):
                self.assertTrue(row["replace"])
                self.assertIn("Local wording", row["before"])
                if row["mode"] == "cleared":
                    self.assertEqual(row["saved"], [])
                else:
                    self.assertEqual(len(row["saved"]), 1)
                    replaced = row["mode"] == "replace"
                    self.assertIn("New wording" if replaced else "Old wording", row["saved"][0])
                    self.assertIn("Second draft" if replaced else "First draft", row["saved"][0])
                self.assertEqual(row["calls"], [{"cancel": True}] if row["mode"] == "cleared" else [])
                self.assertEqual(row["local"], [{"cmd": "browser-read-status"}] * 2)

    def test_pending_reviews_jumps_to_current_kept_wording_without_reviewing_it(self):
        rows = self.run_script(r"""
 const rows=[], origin="https://school.example.test";
 El.prototype.isConnected=true;
 for(const mode of ["review","configured","discard","replace","cleared","setup"]){
   const configured=mode==="configured", native=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     native.push(q);
     if(q.course_clue)return {profile:"canvas-discover-courses-v1",origin,course_clue:q.course_clue,
       coverage_complete:false,matches:[]};
     return null;
   }}}},configured?"canvas browser-test":"gmail browser-test");
   const doc=p.run("document");
   El.prototype.focus=function(){doc.activeElement=this;};
   await p.get("skip-account-setup").listeners.click();
   p.handlers["browser-read-status"]=()=>({status:"browser-read-consent",scope:"selected-browser-text",
     authority:"local-consent-only",phase:"expired",origin,generation:7,remaining_seconds:0});
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const button=(root,label)=>walk(root).findLast(n=>n._text===label&&n.listeners.click&&!n.disabled);
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   await say("Email my ACCT professor with subject “Private synthetic subject” and message “Private synthetic body”");
   await button(chat,"Review selected browser text instead").listeners.click();
   const panel=p.get("chat-pending-reviews"),list=p.get("chat-pending-review-list");
   panel.open=true;p.run("renderPendingChatReviewPanel()");
   const label="Go to kept professor wording";
   const jump=button(list,label), kept=button(chat,configured?"Resume set-aside professor wording":"Review kept professor wording");
   const privateInPanel=list.textContent.includes("Private synthetic");
   if(mode==="discard")await button(chat,"Discard set-aside professor wording").listeners.click();
   if(mode==="replace"){
     await say("Email my ACCT professor with subject “Next subject” and message “Next wording”");
     await button(chat,"Review selected browser text instead").listeners.click();
     await button(chat,"Keep the new wording instead").listeners.click();
   }
   if(mode==="cleared")await p.run("clearChat()");
   if(mode==="setup")await p.get("open-account-setup").listeners.click();
   const before={native:native.length,requests:p.calls.length,transcript:chat.textContent,composer:p.get("chat-text").value};
   const current=button(list,label);
   if(mode==="replace"){
     jump?.listeners.click();
     if(doc.activeElement===kept)throw Error("Old jump focused discarded wording");
     current?.listeners.click();
   }else jump?.listeners.click();
   const after={native:native.length,requests:p.calls.length,transcript:chat.textContent,composer:p.get("chat-text").value};
   const target=button(chat,configured?"Resume set-aside professor wording":"Review kept professor wording");
   rows.push({mode,offered:!!jump,remaining:!!current,focused:!!target&&target===doc.activeElement,
     privateInPanel,before,after,result:chat.textContent.includes("Kept professor wording Private synthetic body")});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(mode=row["mode"]):
                still_kept = row["mode"] in ("review", "configured", "replace")
                self.assertTrue(row["offered"])
                self.assertEqual(row["remaining"], still_kept)
                self.assertEqual(row["focused"], still_kept)
                self.assertEqual(row["before"], row["after"])
                self.assertFalse(row["privateInPanel"])
                self.assertFalse(row["result"])

    def test_professor_browser_fallback_can_resume_only_authored_wording(self):
        rows = self.run_script(r"""
 const rows=[], origin="https://class.example.test";
 for(const mode of ["no-course","edited","empty","occupied"]){
   const native=[];
   let returnCourse=["edited","occupied"].includes(mode);
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     native.push(q);
     if(q.course_clue)return {profile:"canvas-discover-courses-v1",origin,course_clue:q.course_clue,
        matches:returnCourse?[{course_id:"82",code:"ACCT",name:"Accounting"}]:[],coverage_complete:false};
     if(q.syllabus_course_id)return {profile:"canvas-discover-syllabus-v1",origin,course_id:"82",contacts:[],
       resource_sha256:"a".repeat(64),draft_ticket:"c".repeat(32),student_sections:["3"],
       teachers:[{name:"Instructor",address:"old@example.test",section_id:"3"}]};
     return null;
   }}}},"canvas browser-test");
   p.handlers["browser-read-status"]=()=>({status:"browser-read-consent",scope:"selected-browser-text",authority:"local-consent-only",
     phase:"expired",origin,generation:7,remaining_seconds:0});
   await p.get("skip-account-setup").listeners.click();
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const button=label=>walk(chat).find(n=>n._text===label&&n.listeners.click);
   await say(mode==="empty"?"Email my ACCT professor":"Email my ACCT professor with subject “Office hours” and message “Can we meet?”");
   if(["edited","occupied"].includes(mode)){
     await button("ACCT · Accounting").listeners.click();
     await button("Draft to Instructor <old@example.test> · Section 3").listeners.click();
     await say("Professor draft subject: Meeting after class");
     await say("Professor draft body: May we meet next week?");
     if(mode==="occupied"){
       await button("Set this professor draft aside").listeners.click();
       returnCourse=false;
       await say("Email my ACCT professor with subject “Other subject” and message “Other message”");
     }
   }
   await button("Review selected browser text instead").listeners.click();
   const has=Boolean(p.run("setAsideProfessorWording"));
   if(has)await say("Resume set-aside professor wording");
   const prompt=p.run("pendingProfessorCourse");
   rows.push({mode,has,native,wording:prompt?.wording??null,topic:prompt?.topic??null,
      local:prompt?.draftOnly??null,origin:prompt?.smsOrigin??null});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(rows, [
            dict(mode='no-course', has=True, native=[dict(course_clue='ACCT'),dict(cancel=True)],
                 wording='Can we meet?',topic='Office hours',local=True,origin=None),
            dict(mode='edited', has=True, native=[dict(course_clue='ACCT'),dict(syllabus_course_id='82'),dict(cancel=True)],
                 wording='May we meet next week?',topic='Meeting after class',local=True,origin=None),
            dict(mode='empty', has=False, native=[dict(course_clue='ACCT'),dict(cancel=True)],
                 wording=None,topic=None,local=None,origin=None),
            dict(mode='occupied', has=True,
                 native=[dict(course_clue='ACCT'),dict(syllabus_course_id='82'),dict(cancel=True),dict(course_clue='ACCT'),dict(cancel=True)],
                 wording='May we meet next week?',topic='Meeting after class',local=True,origin=None),
        ])

    def test_saved_browser_text_list_rejects_noncanonical_projection_urls(self):
        rows = self.run_script(r"""
 const rows=[], origin="https://class.example.test", id="12345678-1234-4234-8234-123456789012";
 for(const [mode,url] of [["exact",origin+"/notes"],["control",origin+"/note\ns"],["userinfo","https://hidden@class.example.test/notes"]]){
   const p=await boot();
   p.handlers["browser-selection-saved"]=()=>({status:"saved-browser-sources-v1",truncated:false,omitted:0,excluded:0,
     items:[{id,source_id:"selected:"+id,sha256:"a".repeat(64),kind:"text",eligible:true,url}]});
   p.get("chat-text").value="Show saved browser selections";
   await p.run("sendChat({preventDefault(){}})");
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   rows.push({mode,offered:walk(chat).some(n=>n._text==="Preview saved text"&&n.listeners.click),text:chat.textContent,
     calls:p.calls.filter(q=>q.cmd.startsWith("browser-"))});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 3)
        for row in rows:
            with self.subTest(mode=row['mode']):
                exact = row['mode'] == 'exact'
                self.assertEqual(row['offered'], exact)
                self.assertEqual(row['calls'], [dict(cmd='browser-selection-saved')])
                if not exact:
                    self.assertIn('Saved browser selections could not be checked', row['text'])

    def test_canvas_course_preview_does_not_open_chrome_until_selection(self):
        row = self.run_script(r"""
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request);
   return {profile:"canvas-discover-courses-v1",course_clue:request.course_clue,
     origin:"https://school.example.test",coverage_complete:false,
     course_navigation_ticket:"a".repeat(32),
     matches:[{course_id:"82",code:"ACCT",name:"Accounting"}]};
 }}}},"canvas");
 p.get("chat-text").value="Open Canvas course ACCT";
 await p.run("sendChat({preventDefault(){}})");
 process.stdout.write(JSON.stringify({calls,text:p.get("chat-transcript").textContent}));
""")
        self.assertEqual(row['calls'], [{'course_clue': 'ACCT'}])
        self.assertIn('ACCT · Accounting', row['text'])
        self.assertIn('Only one Canvas course page was checked', row['text'])

    def test_local_instructor_and_navigation_course_reviews_require_current_canvas(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const mode of ["instructor-initial","instructor-visible","instructor-pending","navigation-visible","navigation-pending","navigation-pending-invalid","navigation-pending-clear","navigation-current"]){
   const origin="https://school.example.test", requests=[], pending=deferred(), started=deferred();
   const instructor={profile:"canvas-instructor-names-v1",origin,course_id:"82",
     resource_sha256:"e".repeat(64),teachers:[{name:"Synthetic Instructor",section_id:"3",matches_section:true}]};
   const launch={profile:"canvas-course-navigation-v1",origin,course_id:"82",
     status:"launch-requested",url:origin+"/courses/82"};
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     requests.push(q);
     if(q.course_clue)return {profile:"canvas-discover-courses-v1",origin,course_clue:q.course_clue,
       coverage_complete:false,course_navigation_ticket:"a".repeat(32),matches:[{course_id:"82",code:"ACCT",name:"Accounting"}]};
     if(q.instructor_only){
       started.resolve();
       return mode==="instructor-pending" ? pending.promise : instructor;
     }
     if(q.course_navigation_ticket){
       started.resolve();
       return mode.startsWith("navigation-pending") ? pending.promise : launch;
     }
     return null;
   }}}},"canvas canvas-instructor-test");
   await p.get("skip-account-setup").listeners.click();
   const nav=mode.startsWith("navigation");
   p.get("chat-text").value=nav ? "Open Canvas course ACCT" : "Who teaches my ACCT class?";
   await p.run("sendChat({preventDefault(){}})");
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const choice=walk(chat).find(n=>n._text==="ACCT · Accounting" && n.listeners.click);
   const change=initial=>p.run("window.dispatchEvent({type:'imperium-canvas-connection-changed',detail:{initial:"+initial+"}})");
   if(mode==="instructor-pending" || mode.startsWith("navigation-pending")){
     const work=choice.listeners.click();
     await started.promise;
     change(false);
     if(mode==="navigation-pending-clear")await p.run("clearChat()");
     const reply = mode==="navigation-pending-invalid" ? {...launch,origin:"https://different.example.test"} : launch;
     pending.resolve(nav ? reply : instructor);
     await work;
   }else{
     if(mode!=="navigation-current")change(mode==="instructor-initial");
     await choice.listeners.click();
   }
   rows.push({mode,requests,instructor:chat.textContent.includes("Synthetic Instructor"),
     launched:chat.textContent.includes("Chrome accepted the request"),
     earlier:chat.textContent.includes("Chrome accepted the earlier Canvas request"),
     address:chat.textContent.includes(origin+"/courses/82"),busy:p.run("chatBusy")});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 8)
        find = dict(course_clue='ACCT')
        instructor = dict(syllabus_course_id='82', instructor_only=True)
        launch = dict(course_navigation_ticket='a'*32, course_id='82')
        for row in rows:
            with self.subTest(mode=row['mode']):
                mode = row['mode']
                expected = [find]
                if mode in ('instructor-initial', 'instructor-pending'):
                    expected.append(instructor)
                if mode == 'navigation-current' or mode.startswith('navigation-pending'):
                    expected.append(launch)
                if mode == 'navigation-pending-clear':
                    expected.append(dict(cancel=True))
                self.assertEqual(row['requests'], expected)
                self.assertEqual(row['instructor'], mode == 'instructor-initial')
                self.assertEqual(row['launched'], mode == 'navigation-current')
                self.assertEqual(row['earlier'], mode == 'navigation-pending')
                self.assertEqual(row['address'], mode == 'navigation-current')
                self.assertFalse(row['busy'])

    def test_native_account_setup_only_opens_reviews_on_explicit_click(self):
        row = self.run_script(r"""
 const requests=[];const answer=deferred();
 const native=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
  requests.push(request);return answer.promise;
 }}}}, "canvas gmail");
 const visible=!native.get('account-setup').hidden;
 const initialCount=requests.length;
 native.get('skip-account-setup').listeners.click();
 const skipped=native.get('account-setup').hidden;
 native.get('open-account-setup').listeners.click();
 const reopened=!native.get('account-setup').hidden;
 const canvas=native.get('setup-canvas').listeners.click();
 const blocked=native.get('setup-gmail').disabled;
 await native.get('setup-gmail').listeners.click();
 answer.resolve({profile:'canvas-connection-message-v1',message:'Review closed'});
 await canvas;
 await native.get('setup-gmail').listeners.click();
 const browser=await boot();
 await browser.get('setup-canvas').listeners.click();
 process.stdout.write(JSON.stringify({visible,initialCount,skipped,reopened,blocked,requests,
  nativeCalls:native.calls.map(x=>x.cmd),browserCalls:browser.calls.map(x=>x.cmd),
  browserHidden:browser.get('account-setup').hidden}));

""")
        self.assertTrue(row['visible'])
        self.assertEqual(row['initialCount'], 0)
        self.assertTrue(row['skipped'])
        self.assertTrue(row['reopened'])
        self.assertTrue(row['blocked'])
        self.assertEqual(row['requests'], [{'connect': True}, {'gmail_action': 'connect'}])
        self.assertEqual(row['nativeCalls'], ['model-status'])
        self.assertEqual(row['browserCalls'], ['model-status'])
        self.assertTrue(row['browserHidden'])

    def test_setup_only_offers_provisioned_accounts(self):
        rows = self.run_script(r'''
 const rows=[];
 for(const accounts of ["", "canvas", "gmail"]){
  const requests=[];
  const p=await boot({messageHandlers:{canvasAssignment:{async postMessage(request){
   requests.push(request);return {profile:"canvas-connection-message-v1",message:"Review closed"};
  }}}}, accounts);
  await p.get("setup-canvas").listeners.click();
  await p.get("setup-gmail").listeners.click();
  await p.get("setup-gmail-status").listeners.click();
  await p.get("setup-gmail-disconnect").listeners.click();
  let calendarPicks=0;
  p.get("calendar-file").click=()=>calendarPicks++;
  p.get("setup-calendar").listeners.click();
  p.get("skip-account-setup").listeners.click();
  p.get("setup-calendar").listeners.click();
  rows.push([p.get("setup-canvas").hidden,p.get("setup-gmail-controls").hidden,requests,
             p.get("setup-account-status").textContent,calendarPicks]);
 }
 process.stdout.write(JSON.stringify(rows));''')
        self.assertEqual(rows, [
            [True, True, [], "", 1],
            [False, True, [{"connect": True}], "", 1],
            [True, False, [{"gmail_action": "connect"}, {"gmail_action": "status"},
                           {"gmail_action": "disconnect"}], "", 1],
        ])

    def test_typed_gmail_pending_cancel_has_a_dedicated_native_action(self):
        result = self.run_script(r"""
 const rows=[];
 for (const setup of ["gmail","google-workspace workspace-gmail-send"]) {
   const calls=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
     calls.push(request);
     return {profile:"canvas-connection-message-v1",message:"Gmail sign-in status checked."};
   }}}},setup);
   await p.get("skip-account-setup").listeners.click();
   const input=p.get("chat-text");
   input.value="Cancel Gmail sign-in";
   await p.get("chat-form").listeners.submit({preventDefault(){}});
   rows.push(calls);
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(result, [[{'gmail_action':'cancel-sign-in'}], []])

    def test_sender_setup_keeps_pending_cancel_distinct_from_disconnect(self):
        result = self.run_script(r"""
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   const action=request.gmail_action;
   calls.push(action);
   const profile="canvas-connection-message-v1";
   if (action==="connect") return {profile,phase:"awaiting-consent",message:"Finish sign-in"};
   if (calls.length===2) return {profile,message:"Review was canceled."};
   return {profile,phase:"connected",message:"Gmail connected as student@example.test"};
 }}}},"gmail");
 const button=p.get("setup-gmail-disconnect");
 await p.get("setup-gmail").listeners.click();
 const pending=button.textContent;
 await button.listeners.click();
 const declined=button.textContent;
 await button.listeners.click();
 process.stdout.write(JSON.stringify({calls,pending,declined,connected:button.textContent}));
""")
        self.assertEqual(result, {'calls':['connect','cancel-sign-in','cancel-sign-in'],
                                  'pending':'Cancel Gmail sign-in','declined':'Cancel Gmail sign-in',
                                  'connected':'Disconnect Gmail'})

    def test_sender_setup_ignores_pending_status_from_a_previous_visit(self):
        result = self.run_script(r"""
 const calls=[];
 const late=deferred();
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request.gmail_action);
   const profile="canvas-connection-message-v1";
   if (request.gmail_action==="connect") return late.promise;
   if (request.gmail_action==="status") return {profile,phase:"exchanging",message:"Checking sign-in"};
   return {profile,phase:"disconnected",message:"Gmail sign-in canceled."};
 }}}},"gmail");
 const button=p.get("setup-gmail-disconnect");
 const old=p.get("setup-gmail").listeners.click();
 await p.run("closeAccountSetup()");
 await p.get("open-account-setup").listeners.click();
 late.resolve({profile:"canvas-connection-message-v1",phase:"awaiting-consent",message:"Old sign-in"});
 await old;
 const reopened=button.textContent;
 await p.get("setup-gmail-status").listeners.click();
 const refreshed=button.textContent;
 await button.listeners.click();
 process.stdout.write(JSON.stringify({calls,reopened,refreshed,finished:button.textContent}));
""")
        self.assertEqual(result, {'calls':['connect','status','cancel-sign-in'],
                                  'reopened':'Disconnect Gmail','refreshed':'Cancel Gmail sign-in',
                                  'finished':'Disconnect Gmail'})

    def test_setup_reader_cancel_keeps_pending_intent_until_status_is_confirmed(self):
        result = self.run_script(r"""
 const rows=[];
 for (const [purpose, setup, title] of [
   ["calendar","google-calendar","Google Calendar"],
   ["inbox","gmail-inbox","Gmail inbox"]
 ]) {
   const calls=[];
   const profile=purpose+"-connection-status-v1";
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
     const action=request[purpose+"_action"];
     calls.push(action);
     if (action==="connect") return {profile,phase:"awaiting-consent",message:"Finish sign-in"};
     if (calls.length===2) return {profile:"canvas-connection-message-v1",message:"Review canceled."};
     return {profile,phase:"connected",message:"Already connected"};
   }}}},setup);
   const cancel=p.get(purpose+"-disconnect");
   await p.get(purpose+"-connect").listeners.click();
   const pending=cancel.textContent;
   await cancel.listeners.click();
   const declined=cancel.textContent;
   await cancel.listeners.click();
   rows.push({title,calls,pending,declined,connected:cancel.textContent});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in result:
            with self.subTest(title=row['title']):
                self.assertEqual(row['calls'], ['connect', 'cancel-sign-in', 'cancel-sign-in'])
                self.assertEqual(row['pending'], 'Cancel ' + row['title'] + ' sign-in')
                self.assertEqual(row['declined'], row['pending'])
                self.assertEqual(row['connected'], 'Disconnect ' + row['title'])

    def test_setup_clears_completed_standalone_google_status_before_next_visit(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const [purpose,action,profile] of [
   ["inbox","inbox_action","inbox-connection-status-v1"],
   ["calendar","calendar_action","calendar-connection-status-v1"]]){
   const calls=[];
   let account="Previous synthetic account";
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     return {profile,phase:"connected",message:account};
   }}}},"gmail-inbox google-calendar");
   const status=p.get("setup-account-status"), field=p.get("setup-"+purpose+"-feedback");
   const check=p.get(purpose+"-status");
   await check.listeners.click();
   const prior=status.textContent;
   await p.get("skip-account-setup").listeners.click();
   const closed=[status.textContent,field.textContent];
   await p.get("open-account-setup").listeners.click();
   const opened=[status.textContent,field.textContent];
   account="Current synthetic account";
   await check.listeners.click();
   rows.push({purpose,action,prior,closed,opened,current:status.textContent,calls});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(purpose=row['purpose']):
                self.assertIn('Previous synthetic account', row['prior'])
                self.assertEqual(row['closed'], ['', ''])
                self.assertEqual(row['opened'], ['', ''])
                self.assertIn('Current synthetic account', row['current'])
                self.assertEqual(row['calls'], [{row['action']: 'status'}] * 2)

    def test_connected_google_setup_requires_explicit_first_read(self):
        result = self.run_script("""
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request);
   const purpose=request.inbox_action?"inbox":"calendar";
   return {profile:purpose+"-connection-status-v1",phase:"connected",message:"Connected as reader@example.test"};
 }}}},"google-calendar gmail-inbox");
 const click=id=>p.get(id).listeners.click();
 await click("calendar-status");
 await click("inbox-status");
 const before=calls.slice();
 const calendar=p.get("setup-calendar-feedback").textContent;
 const inbox=p.get("setup-inbox-feedback").textContent;
 await click("calendar-read");
 await click("inbox-read");
 process.stdout.write(JSON.stringify({before,calls,calendar,inbox}));
""")
        self.assertEqual(result["before"], [{"calendar_action":"status"}, {"inbox_action":"status"}])
        self.assertEqual(result["calls"][2:], [{"calendar_action":"read"}, {"inbox_action":"read"}])
        self.assertIn("Read next 24 hours", result["calendar"])
        self.assertIn("Preview inbox headers", result["inbox"])

    def test_first_launch_google_return_is_scoped_to_the_original_setup_panel(self):
        rows = self.run_script("""
 const rows=[];
 for(const purpose of ["calendar","inbox"]){
   const calls=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
     calls.push(request);
     const operation=Object.keys(request)[0], declining=request[operation]==="status";
     return {profile:operation.split("_")[0]+"-connection-status-v1",phase:declining?"consent-declined":"awaiting-consent",
       message:declining?"Consent declined. Reconnect or continue.":"Review in browser"};
   }}}},"google-calendar gmail-inbox");
   const click=id=>p.get(id).listeners.click();
   await click(purpose+"-connect");
   const reader=p.run("[...pendingGoogleReaderReturns.keys()][0]");
   const pending=p.run("[...pendingGoogleReaderReturns.values()][0]");
   const steps=()=>p.run("pendingChatReviewSteps().map(step=>step.text)");
   const pendingStep=steps().find(text=>text.includes("finish signing in"));
   await click((purpose==="calendar"?"inbox":"calendar")+"-status");
   const independent=steps().includes(pendingStep);
   await click((purpose==="calendar"?"inbox":"calendar")+"-connect");
   p.run('let fixtureClock=0;Date=class extends Date {static now(){return fixtureClock;}};');
   p.run('briefingRefresh={refreshOnReturn:true,awaySince:0};fixtureClock=900000;');
   const focusStart=calls.length;
   await p.run("window.onFocus()");
   const focusCalls=calls.splice(focusStart);
   await flush();
   const backgroundBriefing=p.calls.some(q=>q.cmd==="local-day-briefing");
   p.run('briefingRefresh=null;');
   await click(purpose+"-connect");
   await click("skip-account-setup");
   await click("open-account-setup");
   await pending.refresh("status",pending.status);
   await p.run("window.onFocus()");
   const afterRetired=calls.length;
   const retiredFeedback=p.get("setup-"+purpose+"-feedback").textContent;
   const retiredStep=steps().some(text=>text.includes("finish signing in"));
   await click(purpose+"-status");
   const declined=p.get("setup-"+purpose+"-feedback").textContent;
   await click(purpose+"-connect");
   rows.push({reader,calls,afterRetired,declined,pendingStep,retiredStep,retiredFeedback,independent,focusCalls,backgroundBriefing});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(rows, [
            {"reader":"Google Calendar","calls":[{"calendar_action":"connect"},{"inbox_action":"status"},{"inbox_action":"connect"},{"calendar_action":"connect"},{"calendar_action":"status"},
                                                {"calendar_action":"connect"}],
             "afterRetired":4,"retiredFeedback":"","independent":True,"declined":"Consent declined. Reconnect or continue.",
             "pendingStep":"Check Google Calendar status after you finish signing in through your browser.",
             "backgroundBriefing":False,"retiredStep":False,"focusCalls":[{"calendar_action":"status"},{"inbox_action":"status"}]},
            {"reader":"Gmail inbox","calls":[{"inbox_action":"connect"},{"calendar_action":"status"},{"calendar_action":"connect"},{"inbox_action":"connect"},{"inbox_action":"status"},
                                             {"inbox_action":"connect"}],
             "afterRetired":4,"retiredFeedback":"","independent":True,"declined":"Consent declined. Reconnect or continue.",
             "pendingStep":"Check Gmail inbox status after you finish signing in through your browser.",
             "backgroundBriefing":False,"retiredStep":False,"focusCalls":[{"inbox_action":"status"},{"calendar_action":"status"}]},
        ])

    def test_google_reader_recovery_requires_an_exact_status_projection(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const reader of ["gmail","calendar"]){
 for(const mode of ["disconnected","surrogate","extra","phase","blank","control","generic-extra"]){
   const gmail=reader==="gmail", key=gmail?"inbox_action":"calendar_action";
   const profile=gmail?"inbox-connection-status-v1":"calendar-connection-status-v1";
   const label=gmail?"Connect Gmail inbox":"Connect Google Calendar";
   const calls=[];
   const status={profile,phase:"disconnected",message:"Reader needs connection"};
   if(mode==="surrogate")status.message="Malformed status\uD800";
   if(mode==="extra")status.account_token="Unexpected synthetic field";
   if(mode==="phase"){status.phase="unknown";status.message="Malformed status";}
   if(mode==="blank")status.message=" ";
   if(mode==="control")status.message="Malformed status\u202e";
   if(mode==="generic-extra"){status.profile="canvas-connection-message-v1";status.message="Malformed status";}
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(q[key]==="connect")return {profile,phase:"browser-unavailable",message:"Browser unavailable"};
     return status;
   }}}},gmail?"gmail-inbox":"google-calendar");
   await p.get("skip-account-setup").listeners.click();
   p.get("chat-text").value=gmail?"Preview my Gmail inbox":"Read Google Calendar";
   await p.run("sendChat({preventDefault(){}})");
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const button=()=>walk(chat).findLast(n=>n.textContent===label&&n.listeners.click&&!n.disabled);
   const offered=Boolean(button());
   if(mode==="disconnected" && offered)await button().listeners.click();
   rows.push({reader,mode,calls,text:chat.textContent,offered,retry:Boolean(button()),busy:p.run("chatBusy")});
 }
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 14)
        for row in rows:
            with self.subTest(reader=row["reader"], mode=row["mode"]):
                valid = row["mode"] == "disconnected"
                key = "inbox_action" if row["reader"] == "gmail" else "calendar_action"
                self.assertEqual(row["calls"], [{key:"read"}] + ([{key:"connect"}] if valid else []))
                self.assertEqual(row["offered"], valid)
                self.assertEqual(row["retry"], valid)
                self.assertEqual("Browser unavailable" in row["text"], valid)
                self.assertEqual("Reader needs connection" in row["text"], valid)
                self.assertNotIn("Malformed status", row["text"])
                self.assertFalse(row["busy"])

    def test_google_reader_status_failures_end_automatic_checks_and_close_retires_visible_steps(self):
        result = self.run_script(r"""
 const assert=require("node:assert/strict");
 const modes=[];
 for(const mode of ["throw","unknown","calendar-refusal","inbox-refusal","close","close-during-status","matching-feedback","browser","foreground"]){
   const calls=[], entered=deferred(), held=deferred();
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage:async request=>{
     calls.push({...request});
     if(request.calendar_action==="connect")return {profile:"calendar-connection-status-v1",
       phase:"awaiting-consent",message:"Calendar review in browser"};
     if(request.inbox_action==="status"&&mode==="inbox-refusal")return {
       profile:"canvas-connection-message-v1",message:"Gmail inbox status was refused."};
     if(request.inbox_action==="status"&&mode==="matching-feedback")return {
       profile:"inbox-connection-status-v1",phase:"consent-declined",message:"Calendar review in browser"};
     if(request.inbox_action==="connect"||request.inbox_action==="status")return {
       profile:"inbox-connection-status-v1",phase:"exchanging",message:"Gmail review in browser"};
     if(request.calendar_action==="status"){
       if(mode==="close-during-status"){
         entered.resolve();
         return held.promise;
       }
       if(mode==="inbox-refusal")return {profile:"calendar-connection-status-v1",
         phase:"exchanging",message:"Calendar review in browser"};
       if(mode==="throw")throw Error("synthetic bridge failure");
       if(mode==="calendar-refusal")return {profile:"canvas-connection-message-v1",message:"Calendar status was refused."};
       return {profile:"unexpected"};
     }
     throw Error("Unexpected bridge action");
   }}}},"google-calendar gmail-inbox browser-test");
   const click=id=>p.get(id).listeners.click();
   await click("calendar-connect");
   await click("inbox-connect");
   const list=p.get("chat-pending-review-list");
   p.get("chat-pending-reviews").open=true;
   p.run("renderPendingChatReviewPanel()");
   assert.match(list.textContent,/Google Calendar status/);
   assert.match(list.textContent,/Gmail inbox status/);
   if(mode==="close-during-status"){
     const checking=p.run("window.onFocus()");
     await entered.promise;
     await click("skip-account-setup");
     await click("open-account-setup");
     held.resolve({profile:"calendar-connection-status-v1",phase:"exchanging",message:"Retired setup result"});
     await checking;
     assert.deepEqual(calls,[{calendar_action:"connect"},{inbox_action:"connect"},{calendar_action:"status"}]);
     assert.equal(p.get("setup-calendar-feedback").textContent,"");
     assert.doesNotMatch(list.textContent,/finish signing in/);
   }else if(mode==="matching-feedback"){
     await click("inbox-status");
     assert.equal(p.get("setup-account-status").textContent,"Calendar review in browser");
   }
   else if(mode==="browser"||mode==="foreground"){
     p.run('var sourceReview=[]; showBrowserTextConsent=async()=>sourceReview.push("browser"); reviewForegroundContext=async (...args)=>sourceReview.push(args.join(":"));');
     p.get("setup-foreground-app").value="chrome";
     p.run("updateCompanionControls()");
     await click(mode==="browser"?"setup-browser-text-review":"setup-foreground-review");
     assert.equal(p.get("account-setup").hidden,true);
     assert.doesNotMatch(list.textContent,/finish signing in/);
     assert.equal(p.run("sourceReview.join()"),mode==="browser"?"browser":"start:chrome");
   }
   else if(mode!=="close"){
     const calendarFailed=mode!=="inbox-refusal";
     const failedReader=calendarFailed?"Google Calendar":"Gmail inbox";
     const activeReader=calendarFailed?"Gmail inbox":"Google Calendar";
     await p.run("window.onFocus()");
     assert.ok(!list.textContent.includes(failedReader+" status"));
     assert.ok(list.textContent.includes(activeReader+" status"));
     await p.run("window.onFocus()");
     assert.equal(calls.filter(q=>q.calendar_action==="status").length,calendarFailed?1:2);
     assert.equal(calls.filter(q=>q.inbox_action==="status").length,calendarFailed?2:1);
   }
   await click("skip-account-setup");
   assert.doesNotMatch(list.textContent,/finish signing in/);
   const afterClose=calls.length;
   await p.run("window.onFocus()");
   assert.equal(calls.length,afterClose);
   if(mode==="matching-feedback"){
     assert.equal(p.get("setup-calendar-feedback").textContent,"");
     assert.equal(p.get("setup-account-status").textContent,"");
   }else assert.equal(p.get(mode==="inbox-refusal"?"setup-calendar-feedback":"setup-inbox-feedback").textContent,"");
   modes.push(mode);
 }
 process.stdout.write(JSON.stringify(modes));
""")
        self.assertEqual(result, ["throw", "unknown", "calendar-refusal", "inbox-refusal", "close",
                                  "close-during-status", "matching-feedback", "browser", "foreground"])

    def test_lead_review_is_configured_and_only_sends_an_open_request(self):
        result = self.run_script(r"""
 const calls=[], pending=deferred();
 const bridge={messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request);
   return calls.length===1 ? {status:"stale-record"} : pending.promise;
 }}}};
 const hidden=(await boot(bridge,"canvas")).get("setup-lead-review").hidden;
 const configured=await boot(bridge,"lead-review");
 const before=calls.length;
 await configured.get("setup-lead-review-open").listeners.click();
 const field=configured.get("setup-lead-review-feedback");
 const feedback=field.textContent;
 await configured.get("skip-account-setup").listeners.click();
 await configured.get("open-account-setup").listeners.click();
 const reopened=field.textContent;
 const inFlight=configured.get("setup-lead-review-open").listeners.click();
 await configured.get("skip-account-setup").listeners.click();
 await configured.get("open-account-setup").listeners.click();
 pending.resolve({status:"applied"});
 await inFlight;
 process.stdout.write(JSON.stringify({hidden,before,calls,feedback,reopened,late:field.textContent}));
""")
        self.assertTrue(result['hidden'])
        self.assertEqual(result['before'], 0)
        self.assertEqual(result['calls'], [{'lead_review': 'open'}] * 2)
        self.assertIn('The lead changed', result['feedback'])
        self.assertEqual(result['reopened'], '')
        self.assertEqual(result['late'], '')

    def test_messages_voice_setup_shows_only_configured_actions_and_ignores_late_feedback(self):
        result = self.run_script(r"""
 const calls=[], waiting=deferred();
 const bridge={messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request);
   if(request.messages_route==="voice-review")return waiting.promise;
   return {phase:"disabled"};
 }}}};
 const hidden=(await boot(bridge,"messages-route")).get("setup-messages-voice").hidden;
 const p=await boot(bridge,"messages-route messages-voice");
 const shown=!p.get("setup-messages-voice").hidden;
 const before=calls.length;
 await p.get("setup-messages-voice-status").listeners.click();
 const disabled=p.get("setup-messages-voice-feedback").textContent;
 const approval=p.get("setup-messages-voice-review").listeners.click();
 await flush();
 const reviewing=p.get("setup-messages-voice-revoke").disabled;
 p.run("accountSetupGeneration++");
 waiting.resolve({phase:"enabled",expires:1893456000});
 await approval;
 const stale=p.get("setup-messages-voice-feedback").textContent;
 await p.get("setup-messages-voice-revoke").listeners.click();
 process.stdout.write(JSON.stringify({hidden,shown,before,calls,disabled,reviewing,stale}));
""")
        self.assertTrue(result['hidden'])
        self.assertTrue(result['shown'])
        self.assertEqual(result['before'], 0)
        self.assertEqual(result['calls'], [
            {'messages_route': 'voice-status'}, {'messages_route': 'voice-review'},
            {'messages_route': 'voice-revoke'},
        ])
        self.assertIn('Voice handoff is off', result['disabled'])
        self.assertTrue(result['reviewing'])
        self.assertEqual(result['stale'], '')

    def test_messages_voice_setup_reopen_requires_current_status(self):
        result = self.run_script(r"""
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request.messages_route);
   return calls.length===1 ? {phase:"enabled",expires:1893456000} : {phase:"review-required"};
 }}}},"messages-route messages-voice");
 const status=p.get("setup-messages-voice-status"), feedback=p.get("setup-messages-voice-feedback");
 await status.listeners.click();
 const first=feedback.textContent;
 p.get("skip-account-setup").listeners.click();
 await p.get("open-account-setup").listeners.click();
 const reopened=feedback.textContent;
 await status.listeners.click();
 process.stdout.write(JSON.stringify({first,reopened,latest:feedback.textContent,calls}));
""")
        self.assertIn('Voice handoff is enabled', result['first'])
        self.assertEqual(result['reopened'], '')
        self.assertIn('Authorization changed', result['latest'])
        self.assertEqual(result['calls'], ['voice-status', 'voice-status'])

    def test_discord_only_setup_advertises_its_connection(self):
        result = self.run_script(r"""
 const bridge={messageHandlers:{canvasAssignment:{postMessage(){throw new Error("Unexpected dispatch");}}}};
 const configured=await boot(bridge,"discord-test");
 const unavailable=await boot(bridge,"");
 const browser=await boot({},"discord-test");
 process.stdout.write(JSON.stringify({
   configured:configured.get("setup-account-scope").textContent,
   browserButtonHidden:browser.get("setup-discord-connect").hidden === true,
   browserScopeHidden:browser.get("setup-discord-scope").hidden === true,
   configuredScopeVisible:configured.get("setup-discord-scope").hidden === false,
   oauthOnlyInstallHidden:configured.get("setup-discord-install").hidden === true,
   unavailable:unavailable.get("setup-account-scope").textContent,
 }));
""")
        self.assertIn('Choose which sources to set up', result['configured'])
        self.assertIn('No account connections', result['unavailable'])
        self.assertTrue(result['browserButtonHidden'])
        self.assertTrue(result['browserScopeHidden'])
        self.assertTrue(result['configuredScopeVisible'])
        self.assertTrue(result['oauthOnlyInstallHidden'])

    def test_discord_only_setup_guidance_focuses_connect_without_authorizing(self):
        result = self.run_script(r"""
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){calls.push(q);}}}}, "discord-test");
 const need=p.get("setup-need"), guidance=p.get("setup-need-guidance");
 let focused=false;
 p.get("setup-discord-connect").focus=()=>{focused=true;};
 p.get("account-setup").hidden=false;
 need.value="discord";
 need.listeners.change?.();
 guidance.children[1]?.listeners.click();
 process.stdout.write(JSON.stringify({shown:!p.get("setup-needs").hidden,focused,calls}));
""")
        self.assertEqual(result, {"shown": True, "focused": True, "calls": []})

    def test_account_access_opens_setup_for_discord_or_messages_only(self):
        rows = self.run_script(r"""
 const calls=[], rows=[];
 const bridge={messageHandlers:{canvasAssignment:{postMessage(q){calls.push(q);}}}};
 for(const configuration of ["discord-test", "messages-route", ""]) {
   const p=await boot(bridge,configuration);
   p.get("account-setup").hidden=true;
   p.run("showAccountAccessInChat()");
   const walk=node=>[node,...node.children.flatMap(walk)];
   const setup=walk(p.get("chat-transcript")).find(node=>node.textContent==="Open account setup" && node.listeners.click);
   setup?.listeners.click();
   rows.push({opened:!p.get("account-setup").hidden,calls:calls.length});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(rows, [
            {"opened": True, "calls": 0}, {"opened": True, "calls": 0},
            {"opened": False, "calls": 0},
        ])

    def test_account_access_routes_only_configured_gmail_sender_diagnostics(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const [configuration, refused] of [["gmail",false],["google-workspace workspace-gmail-send",false],
     ["google-workspace workspace-gmail-send",true],["google-workspace workspace-gmail-inbox",false]]) {
   const calls=[];
   const bridge={messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(q.gmail_action==="status") return {profile:"canvas-connection-message-v1",message:"Sender status checked."};
     if(q.workspace_action==="status") return {phase:"connected",requested_purposes:["gmail-send"],granted_purposes:["gmail-send"]};
     return refused ? null : {profile:"gmail-sender-activity-v1",accepted:7,refused:0,unconfirmed:0};
   }}}};
   const p=await boot(bridge,configuration);
   const walk=node=>[node,...node.children.flatMap(walk)];
   const transcript=p.get("chat-transcript");
   p.run("showAccountAccessInChat()");
   const find=label=>walk(transcript).find(node=>node.textContent===label && node.listeners.click);
   const status=find("Check Gmail sending status"), activity=find("Show Gmail send activity");
   await status?.listeners.click();
   await activity?.listeners.click();
   rows.push({calls, shown:transcript.textContent.includes("Accepted by Gmail: 7"),
     unavailable:transcript.textContent.includes("Local Gmail send activity is unavailable")});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        calls = [{"gmail_action": "status"}, {"gmail_action": "activity"}]
        workspace_calls = [{"workspace_action": "status"}, {"gmail_action": "activity"}]
        self.assertEqual(rows, [
            {"calls": calls, "shown": True, "unavailable": False},
            {"calls": workspace_calls, "shown": True, "unavailable": False},
            {"calls": workspace_calls, "shown": False, "unavailable": True},
            {"calls": [], "shown": False, "unavailable": False},
        ])

    def test_account_access_checks_workspace_reader_purposes_separately(self):
        rows = self.run_script(r"""
 const rows=[];
 for (const [configured, granted] of [
   [["gmail-inbox","calendar-read"],["gmail-inbox"]],
   [["calendar-read"],["calendar-read"]],
   [["gmail-inbox"],["gmail-inbox"]],
 ]) {
   const calls=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     return {phase:"connected",generation:3,email:"reader@example.test",requested_purposes:configured,granted_purposes:granted};
   }}}}, "google-workspace "+configured.map(purpose=>"workspace-"+purpose).join(" "));
   const transcript=p.get("chat-transcript"), walk=node=>[node,...node.children.flatMap(walk)];
   p.run("showAccountAccessInChat()");
   for(const name of ["Gmail inbox","Google Calendar"]) {
     const button=walk(transcript).find(node=>node.textContent==="Check "+name+" status" && node.listeners.click);
     await button?.listeners.click();
   }
   rows.push({calls, inbox:transcript.textContent.includes("Gmail inbox access granted"),
     calendar:transcript.textContent.includes("Google Calendar access granted"),
     missing:transcript.textContent.includes("Google Calendar access was not granted")});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        status = {"workspace_action": "status"}
        self.assertEqual(rows, [
            {"calls": [status, status], "inbox": True, "calendar": False, "missing": True},
            {"calls": [status], "inbox": False, "calendar": True, "missing": False},
            {"calls": [status], "inbox": True, "calendar": False, "missing": False},
        ])

    def test_account_access_rejects_workspace_grants_for_another_configuration(self):
        result = self.run_script(r"""
 let grants=["calendar-read","gmail-inbox"];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(){
   return {phase:"connected",generation:3,email:"calendar@example.test",
     requested_purposes:["calendar-read"],granted_purposes:grants};
 }}}},"google-workspace workspace-calendar-read");
 const transcript=p.get("chat-transcript"),walk=node=>[node,...node.children.flatMap(walk)];
 p.run("showAccountAccessInChat()");
 const check=walk(transcript).find(node=>node.textContent==="Check Google Calendar status" && node.listeners.click);
 await check.listeners.click();
 const refused=transcript.textContent;
 grants=["calendar-read"];
 await check.listeners.click();
 process.stdout.write(JSON.stringify({refused,accepted:transcript.textContent}));
""")
        self.assertIn('Google Calendar status is unavailable', result['refused'])
        self.assertNotIn('access granted', result['refused'])
        self.assertIn('Google Calendar access granted for calendar@example.test', result['accepted'])

    def test_account_access_retires_completed_statuses_and_recovery_links_on_setup_change(self):
        row = self.run_script(r"""
 let email="original@example.test", delay=false;
 const calls=[], pending=deferred(), started=deferred();
 const status=()=>({phase:"connected",generation:3,email,
   requested_purposes:["gmail-inbox","calendar-read"],granted_purposes:["gmail-inbox"]});
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
   calls.push(q);
   if(delay){delay=false;started.resolve();return pending.promise;}
   return status();
 }}}},"google-workspace workspace-gmail-inbox workspace-calendar-read");
 const transcript=p.get("chat-transcript"), walk=node=>[node,...node.children.flatMap(walk)];
 const find=label=>walk(transcript).find(node=>node.textContent===label && node.listeners.click);
 await p.get("skip-account-setup").listeners.click();
 p.run("showAccountAccessInChat()");
 await find("Check Gmail inbox status").listeners.click();
 await find("Check Google Calendar status").listeners.click();
 const before=transcript.textContent;
 const recovery=find("Open Workspace setup for Google Calendar"), oldStatus=status();
 delay=true;
 const inFlight=find("Check Gmail inbox status").listeners.click();
 await started.promise;
 email="replacement@example.test";
 await p.get("open-account-setup").listeners.click();
 await p.get("skip-account-setup").listeners.click();
 await recovery.listeners.click();
 pending.resolve(oldStatus);
 await inFlight;
 const after=transcript.textContent;
 await find("Check Gmail inbox status").listeners.click();
 process.stdout.write(JSON.stringify({before,after,fresh:transcript.textContent,
   calls:calls.length,closed:p.get("account-setup").hidden}));
""")
        self.assertIn('Gmail inbox access granted for original@example.test', row['before'])
        self.assertIn('Open Workspace setup for Google Calendar', row['before'])
        self.assertNotIn('original@example.test', row['after'])
        self.assertNotIn('Open Workspace setup for Google Calendar', row['after'])
        self.assertIn('Gmail inbox access granted for replacement@example.test', row['fresh'])
        self.assertTrue(row['closed'])
        self.assertEqual(row['calls'], 5)

    def test_workspace_account_access_reports_missing_gmail_send_purpose(self):
        row = self.run_script(r"""
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
   calls.push(q);
   return {phase:"connected",generation:3,email:"reader@example.test",
     requested_purposes:["gmail-inbox","gmail-send"],granted_purposes:["gmail-inbox"]};
 }}}},"google-workspace workspace-gmail-inbox workspace-gmail-send");
 const transcript=p.get("chat-transcript"),walk=node=>[node,...node.children.flatMap(walk)];
 const find=label=>walk(transcript).find(node=>node.textContent===label && node.listeners.click);
 p.run("showAccountAccessInChat()");
 await find("Check Gmail sending status").listeners.click();
 process.stdout.write(JSON.stringify({calls,status:transcript.textContent,
   recovery:!!find("Open Workspace setup for Gmail sending")}));
""")
        self.assertEqual(row["calls"], [{"workspace_action": "status"}])
        self.assertTrue(row["recovery"])
        self.assertIn("Gmail sending access was not granted", row["status"])
        self.assertIn("reader@example.test", row["status"])

    def test_workspace_account_access_requires_bound_connection_status(self):
        row = self.run_script(r"""
 const replies=[
   {email:"bad\nlabel@example.test"},
   {generation:-1},
   {generation:undefined},
   {granted_purposes:[]},
   {},
 ];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(){
   return {phase:"connected",generation:3,email:"synthetic@example.test",
     requested_purposes:["gmail-send"],granted_purposes:["gmail-send"],...replies.shift()};
 }}}},"google-workspace workspace-gmail-send");
 const transcript=p.get("chat-transcript"),walk=node=>[node,...node.children.flatMap(walk)];
 p.run("showAccountAccessInChat()");
 const check=walk(transcript).find(node=>node.textContent==="Check Gmail sending status" && node.listeners.click);
 const results=[];
 while(replies.length){
   await check.listeners.click();
   results.push(transcript.textContent);
 }
 process.stdout.write(JSON.stringify(results));
""")
        for invalid in row[:-1]:
            self.assertIn("Gmail sending status is unavailable.", invalid)
            self.assertNotIn("access granted", invalid)
            self.assertNotIn("@example.test", invalid)
        self.assertIn("Gmail sending access granted for synthetic@example.test.", row[-1])

    def test_missing_workspace_grant_opens_setup_without_requesting_consent(self):
        result = self.run_script(r"""
 const calls=[];
 const reply={phase:"connected",generation:3,email:"reader@example.test",requested_purposes:["gmail-inbox","calendar-read"],
   granted_purposes:["gmail-inbox"]};
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){calls.push(q);return reply;}}}},
   "google-workspace workspace-gmail-inbox workspace-calendar-read");
 p.get("account-setup").hidden=true;
 let focused=false;
 p.get("setup-workspace-status").focus=()=>{focused=true;};
 const transcript=p.get("chat-transcript"),walk=node=>[node,...node.children.flatMap(walk)];
 const find=label=>walk(transcript).find(node=>node.textContent===label && node.listeners.click);
 p.run("showAccountAccessInChat()");
 await find("Check Gmail inbox status").listeners.click();
 await find("Check Google Calendar status").listeners.click();
 const inboxLink=Boolean(find("Open Workspace setup for Gmail inbox"));
 await find("Open Workspace setup for Google Calendar").listeners.click();
 const opened=!p.get("account-setup").hidden;
 reply.granted_purposes.push("calendar-read");
 await find("Check Google Calendar status").listeners.click();
 process.stdout.write(JSON.stringify({calls,inboxLink,opened,focused,
   retired:!find("Open Workspace setup for Google Calendar")}));
""")
        self.assertEqual(result, {
            "calls": [{"workspace_action": "status"}] * 4, "inboxLink": False,
            "opened": True, "focused": True, "retired": True,
        })

    def test_account_access_offers_setup_after_workspace_expiry(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const phase of ["expired","disconnected","consent-declined","awaiting-consent","exchanging"]) {
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
   calls.push(q);
   return {phase,requested_purposes:["calendar-read"],granted_purposes:[]};
 }}}},"google-workspace workspace-calendar-read");
 p.get("account-setup").hidden=true;
 const transcript=p.get("chat-transcript"),walk=node=>[node,...node.children.flatMap(walk)];
 const find=label=>walk(transcript).find(node=>node.textContent===label && node.listeners.click);
 p.run("showAccountAccessInChat()");
 await find("Check Google Calendar status").listeners.click();
 const recovery=find("Open Workspace setup for Google Calendar");
 if(recovery) await recovery.listeners.click();
 rows.push({phase,calls,recovery:!!recovery,opened:!p.get("account-setup").hidden});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(phase=row["phase"]):
                recoverable = row["phase"] in ("expired", "disconnected", "consent-declined")
                self.assertEqual(row["calls"], [{"workspace_action": "status"}] * (2 if recoverable else 1))
                self.assertEqual(row["recovery"], recoverable)
                self.assertEqual(row["opened"], recoverable)

    def test_account_access_discards_workspace_status_after_the_card_is_replaced(self):
        result = self.run_script(r"""
 let resolve;
 const pending=new Promise(done=>{resolve=done;});
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(){return pending;}}}},
   "google-workspace workspace-calendar-read");
 const transcript=p.get("chat-transcript"), walk=node=>[node,...node.children.flatMap(walk)];
 p.run("showAccountAccessInChat()");
 const button=walk(transcript).find(node=>node.textContent==="Check Google Calendar status" && node.listeners.click);
 const click=button.listeners.click();
 p.run("showAccountAccessInChat()");
 resolve({phase:"connected",requested_purposes:["calendar-read"],granted_purposes:["calendar-read"]});
 await click;
 process.stdout.write(JSON.stringify(transcript.textContent.includes("Google Calendar access granted")));
""")
        self.assertFalse(result)

    def test_typed_gmail_status_suppresses_a_result_from_prior_setup(self):
        row = self.run_script(r"""
 const held=deferred(), started=deferred(), calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
   calls.push(q);started.resolve();
   return calls.length===1 ? held.promise :
     {profile:"canvas-connection-message-v1",message:"Current sender status"};
 }}}},"gmail");
 await p.get("skip-account-setup").listeners.click();
 const status=()=>{p.get("chat-text").value="Gmail status";return p.run("sendChat({preventDefault(){}})");};
 const pending=status();
 await started.promise;
 await p.get("open-account-setup").listeners.click();
 await p.get("skip-account-setup").listeners.click();
 held.resolve({profile:"canvas-connection-message-v1",message:"Previous sender status"});
 await pending;
 await status();
 process.stdout.write(JSON.stringify({calls,text:p.get("chat-transcript").textContent}));
""")
        self.assertEqual(row['calls'], [{'gmail_action': 'status'}] * 2)
        self.assertNotIn('Previous sender status', row['text'])
        self.assertIn('Current sender status', row['text'])

    def test_account_access_requires_fresh_status_after_setup_changes(self):
        rows = self.run_script(r"""
 const rows=[];
 for (const changed of [false,true]) {
   const held=deferred(), calls=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     return calls.length===1 ? held.promise : {phase:"disconnected"};
   }}}},"google-workspace workspace-calendar-read");
   await p.get("skip-account-setup").listeners.click();
   p.run("showAccountAccessInChat()");
   const transcript=p.get("chat-transcript"), walk=n=>[n,...n.children.flatMap(walk)];
   const button=walk(transcript).find(n=>n.textContent==="Check Google Calendar status");
   const pending=button.listeners.click();
   if(changed){
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
   }
   held.resolve({phase:"connected",email:"reader@example.test",generation:3,
     requested_purposes:["calendar-read"],granted_purposes:["calendar-read"]});
   await pending;
   const before=transcript.textContent;
   if(changed)await button.listeners.click();
   rows.push({changed,before,after:transcript.textContent});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertIn('Google Calendar access granted for reader@example.test', rows[0]['before'])
        self.assertNotIn('reader@example.test', rows[1]['before'])
        self.assertNotIn('Checking…', rows[1]['before'])
        self.assertIn('Google Workspace is disconnected', rows[1]['after'])

    def test_account_access_discards_activity_after_the_card_is_replaced(self):
        result = self.run_script(r"""
 let resolve;
 const pending=new Promise(done=>{resolve=done;});
 const bridge={messageHandlers:{canvasAssignment:{postMessage(){return pending;}}}};
 const p=await boot(bridge,"google-workspace workspace-gmail-send");
 const transcript=p.get("chat-transcript"), walk=node=>[node,...node.children.flatMap(walk)];
 p.run("showAccountAccessInChat()");
 const button=walk(transcript).find(node=>node.textContent==="Show Gmail send activity" && node.listeners.click);
 const click=button.listeners.click();
 p.run("showAccountAccessInChat()");
 resolve({profile:"gmail-sender-activity-v1",accepted:19,refused:0,unconfirmed:0});
 await click;
 process.stdout.write(JSON.stringify(transcript.textContent.includes("Accepted by Gmail: 19")));
""")
        self.assertFalse(result)

    def test_gmail_activity_drops_old_sender_counts_after_setup_changes(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const mode of ["typed-current","typed-stale","card-current","card-stale","card-replaced"]) {
   const calls=[], pending=deferred();
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     return q.gmail_action==="activity" ? pending.promise : {phase:"disconnected"};
   }}}},"gmail");
   const transcript=p.get("chat-transcript"), walk=node=>[node,...node.children.flatMap(walk)];
   let operation;
   if(mode.startsWith("typed")) {
     p.get("chat-text").value="Show Gmail send activity";
     operation=p.run("sendChat({preventDefault(){}})");
   } else {
     p.run("showAccountAccessInChat()");
     const button=walk(transcript).find(node=>node.textContent==="Show Gmail send activity" && node.listeners.click);
     operation=button.listeners.click();
   }
   if(mode.endsWith("stale")) {
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
   }
   if(mode==="card-replaced") p.run("showAccountAccessInChat()");
   pending.resolve({profile:"gmail-sender-activity-v1",accepted:19,refused:0,unconfirmed:0});
   await operation;
   rows.push({mode,calls,shown:transcript.textContent.includes("Accepted by Gmail: 19")});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(mode=row['mode']):
                self.assertEqual(row['calls'], [{'gmail_action': 'activity'}])
                self.assertEqual(row['shown'], row['mode'].endswith('current'))

    def test_discord_installation_can_restart_after_native_begin_failure(self):
        result = self.run_script(r"""
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request.discord_action);
   if(calls.length===1) throw Error("Native setup unavailable");
   return {phase:"awaiting-consent"};
 }}}},"discord-test discord-signed-test");
 const install=p.get("setup-discord-install");
 await install.listeners.click();
 const retryVisible=!install.hidden && !install.disabled;
 if (retryVisible) await install.listeners.click();
 process.stdout.write(JSON.stringify({calls,retryVisible,status:p.get("setup-discord-status").textContent}));
""")
        self.assertTrue(result['retryVisible'])
        self.assertEqual(result['calls'], ['begin', 'begin'])
        self.assertIn('Finish Discord authorization', result['status'])

    def test_discord_installation_displays_code_and_clears_it_after_verification(self):
        result = self.run_script(r"""
 const calls=[], code="c".repeat(24), proof=deferred();
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   const action=request.discord_action; calls.push(action);
   if(action==="begin") return {phase:"awaiting-consent"};
   if(action==="install-begin") return calls.length===2 ?
     {phase:"awaiting-installation",setup_code:code} : proof.promise;
   return {phase:"installation-verified"};
 }}}},"discord-test discord-signed-test");
 const status=p.get("setup-discord-status");
 await p.get("setup-discord-install").listeners.click();
 await p.get("setup-discord-check").listeners.click();
 const displayed=status.textContent.includes(code);
 await p.get("setup-discord-check").listeners.click();
 await p.get("setup-discord-install").listeners.click();
 const acquiring=p.get("setup-discord-check").listeners.click();
 p.get("skip-account-setup").listeners.click();
 proof.resolve({phase:"awaiting-installation",setup_code:code});
 await acquiring;
 const hidden=status.textContent==="";
 await p.get("open-account-setup").listeners.click();
 process.stdout.write(JSON.stringify({calls,displayed,hidden,final:status.textContent}));
""")
        self.assertEqual(result, {
            'calls': ['begin', 'install-begin', 'install-check', 'begin', 'install-begin', 'install-check'],
            'displayed': True, 'hidden': True, 'final': 'Discord installation verified for this setup.',
        })

    def test_discord_installation_challenge_failure_explains_the_correct_retry(self):
        result = self.run_script(r"""
 const calls=[], code="c".repeat(24);
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   const action=request.discord_action; calls.push(action);
   if(action==="begin") return {phase:"awaiting-consent"};
   if(action==="install-begin") return calls.length===2 ? {phase:"check-unavailable"} :
     {phase:"awaiting-installation",setup_code:code};
   return {phase:"installation-verified"};
 }}}},"discord-test discord-signed-test");
 const status=p.get("setup-discord-status"), check=p.get("setup-discord-check");
 await p.get("setup-discord-install").listeners.click();
 await check.listeners.click();
 const failed=status.textContent;
 await check.listeners.click();
 const acquired=status.textContent.includes(code);
 await check.listeners.click();
 process.stdout.write(JSON.stringify({calls,failed,acquired,verified:status.textContent}));
""")
        self.assertEqual(result['calls'], ['begin', 'install-begin', 'install-begin', 'install-check'])
        self.assertIn('Could not start Discord installation verification', result['failed'])
        self.assertTrue(result['acquired'])
        self.assertEqual(result['verified'], 'Discord installation verified for this setup.')

    def test_discord_installation_check_without_code_reports_check_failure(self):
        result = self.run_script(r"""
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   const action=request.discord_action; calls.push(action);
   if(action==="begin") return {phase:"awaiting-consent"};
   if(action==="install-begin") return {phase:"awaiting-installation"};
   return {phase:"check-unavailable"};
 }}}},"discord-test discord-signed-test");
 const check=p.get("setup-discord-check");
 await p.get("setup-discord-install").listeners.click();
 await check.listeners.click();
 await check.listeners.click();
 process.stdout.write(JSON.stringify({calls,status:p.get("setup-discord-status").textContent}));
""")
        self.assertEqual(result['calls'], ['begin', 'install-begin', 'install-check'])
        self.assertIn('Could not check Discord installation', result['status'])

    def test_discord_installation_status_failure_preserves_pending_code(self):
        result = self.run_script(r"""
 const calls=[], code="c".repeat(24);
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   const action=request.discord_action; calls.push(action);
   if(action==="begin") return {phase:"awaiting-consent"};
   if(action==="install-begin") return {phase:"awaiting-installation",setup_code:code};
   return {phase:calls.length===3 ? "check-unavailable" : "installation-verified"};
 }}}},"discord-test discord-signed-test");
 const status=p.get("setup-discord-status");
 await p.get("setup-discord-install").listeners.click();
 await p.get("setup-discord-check").listeners.click();
 await p.get("setup-discord-check").listeners.click();
 const pending=status.textContent;
 await p.get("setup-discord-check").listeners.click();
 process.stdout.write(JSON.stringify({calls,pending,verified:status.textContent}));
""")
        self.assertEqual(result['calls'], ['begin', 'install-begin', 'install-check', 'install-check'])
        self.assertIn('c' * 24, result['pending'])
        self.assertIn('retry', result['pending'])
        self.assertNotIn('c' * 24, result['verified'])

    def test_discord_installation_terminal_status_clears_code_across_reopen(self):
        results = self.run_script(r"""
 const rows=[];
 for(const phase of ["canceled","expired","receipt-unavailable","declined","failed"]) {
   const calls=[], code="c".repeat(24);
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
     const action=request.discord_action; calls.push(action);
     if(action==="begin") return {phase:"awaiting-consent"};
     if(action==="install-begin") return {phase:"awaiting-installation",setup_code:code};
     return {phase};
   }}}},"discord-test discord-signed-test");
   const install=p.get("setup-discord-install"), check=p.get("setup-discord-check");
   const cancel=p.get("setup-discord-cancel"), status=p.get("setup-discord-status");
   await install.listeners.click();
   await check.listeners.click();
   const activeCode=status.textContent.includes(code);
   await (phase==="canceled" ? cancel : check).listeners.click();
   const terminal=status.textContent;
   const retired=!status.textContent.includes(code) && check.hidden && cancel.hidden;
   p.get("skip-account-setup").listeners.click();
   await p.get("open-account-setup").listeners.click();
   await p.run("window.onFocus()");
   rows.push({phase,calls,activeCode,retired,terminal,reopened:!install.hidden && !status.textContent.includes(code)});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in results:
            with self.subTest(phase=row['phase']):
                action = 'cancel' if row['phase'] == 'canceled' else 'install-check'
                self.assertEqual(row['calls'], ['begin', 'install-begin', action])
                self.assertTrue(row['activeCode'])
                self.assertTrue(row['retired'])
                self.assertTrue(row['reopened'])
                if row['phase'] != 'canceled':
                    self.assertIn('Verify Discord installation', row['terminal'])

    def test_discord_installation_after_owner_restart_points_to_installation_retry(self):
        row = self.run_script(r"""
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request.discord_action);
   return {phase: request.discord_action==="begin" ? "awaiting-consent" : "disconnected"};
 }}}},"discord-test discord-signed-test");
 const install=p.get("setup-discord-install"), check=p.get("setup-discord-check");
 await install.listeners.click();
 p.get("skip-account-setup").listeners.click();
 await p.get("open-account-setup").listeners.click();
 await p.run("window.onFocus()");
 const status=p.get("setup-discord-status").textContent;
 process.stdout.write(JSON.stringify({status,calls,retryVisible:!install.hidden,checkHidden:check.hidden}));
""")
        self.assertIn("Choose Verify Discord installation", row["status"])
        self.assertTrue(row["retryVisible"])
        self.assertTrue(row["checkHidden"])
        self.assertEqual(row["calls"], ["begin", "install-begin"])

    def test_discord_installation_expiring_while_closed_suggests_installation_retry(self):
        result = self.run_script(r"""
 const calls=[], receipt=deferred(), code="c".repeat(24);
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   const action=request.discord_action; calls.push(action);
   if(action==="begin") return {phase:"awaiting-consent"};
   if(action==="install-begin") return {phase:"awaiting-installation",setup_code:code};
   return receipt.promise;
 }}}},"discord-test discord-signed-test");
 const install=p.get("setup-discord-install"), check=p.get("setup-discord-check");
 await install.listeners.click();
 await check.listeners.click();
 const pending=check.listeners.click();
 p.get("skip-account-setup").listeners.click();
 receipt.resolve({phase:"expired"});
 await pending;
 await p.get("open-account-setup").listeners.click();
 const feedback=p.get("setup-discord-status").textContent;
 await p.run("window.onFocus()");
 process.stdout.write(JSON.stringify({calls,feedback,retryVisible:!install.hidden,checkHidden:check.hidden}));
""")
        self.assertEqual(result, {
            'calls': ['begin', 'install-begin', 'install-check'],
            'feedback': 'Discord setup expired. Choose Verify Discord installation to start again.',
            'retryVisible': True,
            'checkHidden': True,
        })

    def test_discord_setup_checks_authorization_on_browser_return(self):
        result = self.run_script(r"""
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request.discord_action);
   return {phase:request.discord_action==="begin" ? "awaiting-consent" : "authorized"};
 }}}},"discord-test");
 await p.run("window.onFocus()");
 await p.get("setup-discord-connect").listeners.click();
 await p.run("window.onFocus()");
 await p.run("window.onFocus()");
 process.stdout.write(JSON.stringify({calls,status:p.get("setup-discord-status").textContent}));
""")
        self.assertEqual(result['calls'], ['begin', 'check'])
        self.assertEqual(result['status'], 'Discord approved this setup. VANCE has no ongoing Discord access.')

    def test_discord_setup_can_recheck_pending_authorization(self):
        result = self.run_script(r"""
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request.discord_action);
   return {phase:calls.length < 3 ? "awaiting-consent" : "authorized"};
 }}}},"discord-test");
 await p.get("setup-discord-connect").listeners.click();
 await p.run("window.onFocus()");
 const check=p.get("setup-discord-check");
 const pending=!check.hidden;
 await check.listeners.click();
 await check.listeners.click();
 process.stdout.write(JSON.stringify({calls,pending,hidden:check.hidden,status:p.get("setup-discord-status").textContent}));
""")
        self.assertEqual(result['calls'], ['begin', 'check', 'check'])
        self.assertTrue(result['pending'])
        self.assertTrue(result['hidden'])
        self.assertEqual(result['status'], 'Discord approved this setup. VANCE has no ongoing Discord access.')

    def test_discord_cancel_retires_pending_check(self):
        result = self.run_script(r"""
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request.discord_action);
   return {phase:request.discord_action==="begin" ? "awaiting-consent" : "canceled"};
 }}}},"discord-test");
 await p.get("setup-discord-connect").listeners.click();
 const cancel=p.get("setup-discord-cancel");
 const available=!cancel.hidden;
 await cancel.listeners.click();
 await p.run("window.onFocus()");
 await p.get("setup-discord-check").listeners.click();
 process.stdout.write(JSON.stringify({calls,available,hidden:cancel.hidden,status:p.get("setup-discord-status").textContent}));
""")
        self.assertEqual(result['calls'], ['begin', 'cancel'])
        self.assertTrue(result['available'])
        self.assertTrue(result['hidden'])
        self.assertIn('canceled on this Mac', result['status'])

    def test_discord_decline_retires_pending_check_and_allows_retry(self):
        result = self.run_script(r"""
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request.discord_action);
   return {phase:request.discord_action==="begin" ? "awaiting-consent" : "declined"};
 }}}},"discord-test");
 const connect=p.get("setup-discord-connect"), check=p.get("setup-discord-check");
 await connect.listeners.click();
 await p.run("window.onFocus()");
 const message=p.get("setup-discord-status").textContent;
 const retired=check.hidden;
 await p.run("window.onFocus()");
 await check.listeners.click();
 await connect.listeners.click();
 process.stdout.write(JSON.stringify({calls,message,retired,retried:!check.hidden}));
""")
        self.assertEqual(result['calls'], ['begin', 'check', 'begin'])
        self.assertIn('authorization was declined', result['message'])
        self.assertTrue(result['retired'])
        self.assertTrue(result['retried'])

    def test_discord_reopen_checks_pending_attempt_and_offers_reconnect_after_restart(self):
        result = self.run_script(r"""
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request.discord_action);
   return {phase:request.discord_action==="begin" ? "awaiting-consent" : "disconnected"};
 }}}},"discord-test");
 const connect=p.get("setup-discord-connect"), check=p.get("setup-discord-check");
 await connect.listeners.click();
 p.get("skip-account-setup").listeners.click();
 await p.get("open-account-setup").listeners.click();
 const message=p.get("setup-discord-status").textContent;
 const retired=check.hidden && p.get("setup-discord-cancel").hidden;
 await p.run("window.onFocus()");
 await connect.listeners.click();
 process.stdout.write(JSON.stringify({calls,message,retired}));
""")
        self.assertEqual(result['calls'], ['begin', 'check', 'begin'])
        self.assertEqual(result['message'], 'Start a new Discord connection.')
        self.assertTrue(result['retired'])

    def test_discord_reopen_uses_inflight_one_use_result(self):
        result = self.run_script(r"""
 const calls=[], answer=deferred();
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request.discord_action);
   return request.discord_action==="begin" ? {phase:"awaiting-consent"} : answer.promise;
 }}}},"discord-test");
 await p.get("setup-discord-connect").listeners.click();
 const pending=p.get("setup-discord-check").listeners.click();
 p.get("skip-account-setup").listeners.click();
 const reopened=p.get("open-account-setup").listeners.click();
 answer.resolve({phase:"authorized"});
 await Promise.all([pending,reopened]);
 await p.run("window.onFocus()");
 process.stdout.write(JSON.stringify({calls,status:p.get("setup-discord-status").textContent}));
""")
        self.assertEqual(result['calls'], ['begin', 'check'])
        self.assertEqual(result['status'], 'Discord approved this setup. VANCE has no ongoing Discord access.')

    def test_discord_result_completed_while_closed_is_shown_once(self):
        result = self.run_script(r"""
 const calls=[], answer=deferred();
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request.discord_action);
   return request.discord_action==="begin" ? {phase:"awaiting-consent"} : answer.promise;
 }}}},"discord-test");
 await p.get("setup-discord-connect").listeners.click();
 const pending=p.get("setup-discord-check").listeners.click();
 const close=p.get("skip-account-setup"), open=p.get("open-account-setup");
 close.listeners.click();
 answer.resolve({phase:"authorized"});
 await pending;
 await open.listeners.click();
 const feedback=p.get("setup-discord-status"), first=feedback.textContent;
 await p.run("window.onFocus()");
 close.listeners.click();
 await open.listeners.click();
 process.stdout.write(JSON.stringify({calls,first,second:feedback.textContent}));
""")
        self.assertEqual(result['calls'], ['begin', 'check'])
        self.assertIn('approved the previous setup attempt', result['first'])
        self.assertEqual(result['second'], '')

    def test_discord_decline_while_closed_explains_how_to_retry(self):
        result = self.run_script(r"""
 const calls=[], answer=deferred();
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request.discord_action);
   return request.discord_action==="begin" ? {phase:"awaiting-consent"} : answer.promise;
 }}}},"discord-test");
 const connect=p.get("setup-discord-connect"), check=p.get("setup-discord-check");
 const close=p.get("skip-account-setup"), open=p.get("open-account-setup");
 await connect.listeners.click();
 const pending=check.listeners.click();
 close.listeners.click();
 answer.resolve({phase:"declined"});
 await pending;
 await open.listeners.click();
 const feedback=p.get("setup-discord-status"), first=feedback.textContent;
 const pendingHidden=check.hidden && p.get("setup-discord-cancel").hidden;
 await p.run("window.onFocus()");
 close.listeners.click();
 await open.listeners.click();
 const second=feedback.textContent;
 await connect.listeners.click();
 process.stdout.write(JSON.stringify({calls,first,second,pendingHidden}));
""")
        self.assertEqual(result['calls'], ['begin', 'check', 'begin'])
        self.assertEqual(result['first'], 'Discord authorization was declined. Choose Connect Discord to try again.')
        self.assertEqual(result['second'], '')
        self.assertTrue(result['pendingHidden'])

    def test_discord_installation_verified_while_closed_is_shown_once(self):
        result = self.run_script(r"""
 const calls=[], answer=deferred();
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   const action=request.discord_action; calls.push(action);
   if(action==="begin") return {phase:"awaiting-consent"};
   if(action==="install-begin") return {phase:"awaiting-installation",setup_code:"c".repeat(24)};
   return answer.promise;
 }}}},"discord-test discord-signed-test");
 const install=p.get("setup-discord-install"), check=p.get("setup-discord-check");
 const close=p.get("skip-account-setup"), open=p.get("open-account-setup");
 await install.listeners.click();
 await check.listeners.click();
 const pending=check.listeners.click();
 close.listeners.click();
 answer.resolve({phase:"installation-verified"});
 await pending;
 await open.listeners.click();
 const status=p.get("setup-discord-status"), first=status.textContent;
 const canStart=!install.hidden;
 close.listeners.click();
 await open.listeners.click();
 process.stdout.write(JSON.stringify({calls,first,second:status.textContent,canStart}));
""")
        self.assertEqual(result['calls'], ['begin', 'install-begin', 'install-check'])
        self.assertEqual(result['first'], 'Discord installation verified for the previous setup attempt.')
        self.assertEqual(result['second'], '')
        self.assertTrue(result['canStart'])

    def test_discord_terminal_check_retires_pending_controls_and_allows_reconnect(self):
        for phase, message in (('expired', 'setup expired'),
                               ('receipt-unavailable', 'publisher could not recover this setup')):
            with self.subTest(phase=phase):
                result = self.run_script(f"const terminalPhase={phase!r};" + r"""
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request.discord_action);
   return {phase:request.discord_action==="begin" ? "awaiting-consent" : terminalPhase};
 }}}},"discord-test");
 const connect=p.get("setup-discord-connect"), check=p.get("setup-discord-check");
 await connect.listeners.click();
 await p.run("window.onFocus()");
 const message=p.get("setup-discord-status").textContent;
 const retired=check.hidden && p.get("setup-discord-cancel").hidden;
 await p.run("window.onFocus()");
 await check.listeners.click();
 await connect.listeners.click();
 process.stdout.write(JSON.stringify({calls,message,retired,retried:!check.hidden}));
""")
                self.assertEqual(result['calls'], ['begin', 'check', 'begin'])
                self.assertIn(message, result['message'])
                self.assertTrue(result['retired'])
                self.assertTrue(result['retried'])

    def test_discord_unavailable_check_preserves_retry_and_cancel(self):
        result = self.run_script(r"""
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request.discord_action);
   const phases=["awaiting-consent", "check-unavailable", "authorized"];
   return {phase:phases[calls.length-1]};
 }}}},"discord-test");
 const check=p.get("setup-discord-check"), cancel=p.get("setup-discord-cancel");
 const status=p.get("setup-discord-status");
 await p.get("setup-discord-connect").listeners.click();
 await check.listeners.click();
 const recoverable=!check.hidden && !cancel.hidden;
 const retryMessage=status.textContent;
 await check.listeners.click();
 process.stdout.write(JSON.stringify({calls,recoverable,retryMessage,
   retired:check.hidden && cancel.hidden,status:status.textContent}));
""")
        self.assertEqual(result['calls'], ['begin', 'check', 'check'])
        self.assertTrue(result['recoverable'])
        self.assertIn('Choose Check Discord authorization to retry', result['retryMessage'])
        self.assertTrue(result['retired'])
        self.assertEqual(result['status'], 'Discord approved this setup. VANCE has no ongoing Discord access.')

    def test_discord_replacing_pending_setup_hides_retired_controls_immediately(self):
        result = self.run_script(r"""
 const calls=[], replacement=deferred();
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request.discord_action);
   return calls.length===1 ? {phase:"awaiting-consent"} : replacement.promise;
 }}}},"discord-test");
 const connect=p.get("setup-discord-connect"), check=p.get("setup-discord-check");
 const cancel=p.get("setup-discord-cancel"), feedback=p.get("setup-discord-status");
 await connect.listeners.click();
 const pending=connect.listeners.click();
 const cleared=check.hidden && cancel.hidden && !feedback.textContent.includes("Finish Discord");
 replacement.resolve({phase:"failed"});
 await pending;
 process.stdout.write(JSON.stringify({calls,cleared,hidden:check.hidden && cancel.hidden}));
""")
        self.assertEqual(result['calls'], ['begin', 'begin'])
        self.assertTrue(result['cleared'])
        self.assertTrue(result['hidden'])

    def test_discord_reopen_keeps_retry_controls_after_bridge_failure(self):
        result = self.run_script(r"""
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request.discord_action);
   if(calls.length===2) return Promise.reject(new Error("bridge unavailable"));
   return {phase:calls.length===1 ? "awaiting-consent" : "authorized"};
 }}}},"discord-test");
 await p.get("setup-discord-connect").listeners.click();
 p.get("skip-account-setup").listeners.click();
 await p.get("open-account-setup").listeners.click();
 const check=p.get("setup-discord-check"), cancel=p.get("setup-discord-cancel");
 const retryVisible=!check.hidden && !cancel.hidden;
 if(retryVisible) await check.listeners.click();
 process.stdout.write(JSON.stringify({calls,retryVisible,status:p.get("setup-discord-status").textContent}));
""")
        self.assertTrue(result['retryVisible'])
        self.assertEqual(result['calls'], ['begin', 'check', 'check'])
        self.assertEqual(result['status'], 'Discord approved this setup. VANCE has no ongoing Discord access.')

    def test_discord_cancel_failure_reports_uncertainty_and_allows_retry(self):
        result = self.run_script(r"""
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request.discord_action);
   if(calls.length===2) throw new Error("bridge unavailable");
   return {phase:calls.length===1 ? "awaiting-consent" : "canceled"};
 }}}},"discord-test");
 const cancel=p.get("setup-discord-cancel"), check=p.get("setup-discord-check");
 await p.get("setup-discord-connect").listeners.click();
 await cancel.listeners.click();
 const message=p.get("setup-discord-status").textContent;
 const retryVisible=!cancel.hidden && !cancel.disabled && !check.hidden;
 await cancel.listeners.click();
 process.stdout.write(JSON.stringify({calls,message,retryVisible,retired:cancel.hidden && check.hidden}));
""")
        self.assertEqual(result['calls'], ['begin', 'cancel', 'cancel'])
        self.assertIn('Could not confirm Discord setup cancellation', result['message'])
        self.assertTrue(result['retryVisible'])
        self.assertTrue(result['retired'])

    def test_discord_native_check_failure_preserves_pending_setup(self):
        result = self.run_script(r"""
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request.discord_action);
   return [{phase:"awaiting-consent"}, {message:"Discord setup is unavailable."}, {phase:"canceled"}][calls.length-1];
 }}}},"discord-test");
 const check=p.get("setup-discord-check"), cancel=p.get("setup-discord-cancel");
 await p.get("setup-discord-connect").listeners.click();
 await check.listeners.click();
 const retryVisible=!check.hidden && !cancel.hidden;
 if(retryVisible) await cancel.listeners.click();
 process.stdout.write(JSON.stringify({calls,retryVisible,canceled:check.hidden && cancel.hidden}));
""")
        self.assertEqual(result, {"calls": ["begin", "check", "cancel"], "retryVisible": True, "canceled": True})

    def test_discord_bridge_failure_keeps_pending_check_retryable(self):
        result = self.run_script(r"""
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request.discord_action);
   if(calls.length===2) return Promise.reject(new Error("bridge unavailable"));
   return {phase:calls.length===1 ? "awaiting-consent" : "authorized"};
 }}}},"discord-test");
 const check=p.get("setup-discord-check"), cancel=p.get("setup-discord-cancel");
 const status=p.get("setup-discord-status");
 await p.get("setup-discord-connect").listeners.click();
 await check.listeners.click();
 const retryMessage=status.textContent;
 const canRetry=!check.hidden && !check.disabled && !cancel.hidden && !cancel.disabled;
 await check.listeners.click();
 process.stdout.write(JSON.stringify({calls,retryMessage,canRetry,retired:check.hidden && cancel.hidden}));
""")
        self.assertEqual(result['calls'], ['begin', 'check', 'check'])
        self.assertIn('Choose Check Discord authorization to retry', result['retryMessage'])
        self.assertTrue(result['canRetry'])
        self.assertTrue(result['retired'])

    def test_calendar_only_workspace_setup_describes_only_available_planning_sources(self):
        result = self.run_script(r"""
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(){throw Error("unexpected native call");}}}},
    "google-workspace workspace-calendar-read messages-calendar");
 const need=p.get("setup-need"), guidance=p.get("setup-need-guidance");
 need.value="day";
 await need.listeners.change();
 process.stdout.write(JSON.stringify({text:guidance.textContent,
    controls:guidance.children.filter(child=>child.listeners.click).map(child=>child.textContent)}));
""")
        self.assertIn('primary calendar', result['text'])
        self.assertIn('Unavailable in this build: Canvas.', result['text'])
        self.assertNotIn('Canvas supplies', result['text'])
        self.assertEqual(result['controls'], ['Go to Google Workspace setup'])

    def test_workspace_setup_refuses_malformed_account_label_before_preview(self):
        result = self.run_script(r"""
 const calls=[];
 let email="invalid account@example.test";
 let generation=3;
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request);
   if(request.workspace_action==="status")
     return {phase:"connected",generation,email,granted_purposes:["calendar-read"]};
   return {profile:"workspace-calendar-preview-v1",account_label:email,usable_complete:true,rows:[]};
 }}}},"google-workspace workspace-calendar-read");
 const check=p.get("setup-workspace-status"), read=p.get("setup-workspace-read-calendar");
 const field=p.get("setup-workspace-feedback");
 await check.listeners.click();
 const refused={disabled:read.disabled,text:field.textContent};
 await read.listeners.click();
 email="calendar@example.test";
 generation=4;
 await check.listeners.click();
 await read.listeners.click();
 process.stdout.write(JSON.stringify({refused,calls,final:field.textContent}));
""")
        self.assertTrue(result['refused']['disabled'])
        self.assertNotIn('invalid account', result['refused']['text'])
        self.assertEqual(result['calls'], [
            {'workspace_action': 'status'}, {'workspace_action': 'status'},
            {'workspace_action': 'read-calendar', 'workspace_account': 'calendar@example.test',
             'workspace_generation': 4},
        ])
        self.assertIn('calendar@example.test', result['final'])

    def test_workspace_malformed_connected_response_keeps_consent_pending(self):
        result = self.run_script(r"""
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request.workspace_action);
   if(calls.length===1) return {phase:"awaiting-consent"};
   if(calls.length===2) return {phase:"connected",granted_purposes:["gmail-inbox"]};
   return {phase:"connected",generation:3,email:"reader@example.test",granted_purposes:["gmail-inbox"]};
 }}}},"google-workspace workspace-gmail-inbox");
 await p.get("setup-workspace-connect").listeners.click();
 await p.run("window.onFocus()");
 const preview=p.get("setup-workspace-preview-inbox");
 const blocked=preview.disabled;
 await preview.listeners.click();
 await p.run("window.onFocus()");
 process.stdout.write(JSON.stringify({calls,blocked,restored:!preview.disabled}));
""")
        self.assertEqual(result, {'calls': ['connect', 'status', 'status'], 'blocked': True, 'restored': True})

    def test_workspace_return_retries_after_unavailable_status(self):
        result = self.run_script(r"""
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request.workspace_action);
   if(calls.length===1) return {phase:"awaiting-consent"};
   if(calls.length===2) return {profile:"canvas-connection-message-v1",
     message:"Google Workspace request is unavailable."};
   return {phase:"connected",generation:3,email:"workspace@example.test",granted_purposes:["gmail-inbox"]};
 }}}},"google-workspace workspace-gmail-inbox workspace-calendar-read");
 await p.get("setup-workspace-connect").listeners.click();
 await p.run("window.onFocus()");
 const retry=p.get("setup-workspace-feedback").textContent;
 await p.get("setup-workspace-status").listeners.click();
 await p.run("window.onFocus()");
 process.stdout.write(JSON.stringify({calls,retry,status:p.get("setup-workspace-feedback").textContent}));
""")
        self.assertEqual(result['calls'], ['connect', 'status', 'status'])
        self.assertIn('Choose Check Google Workspace connection to retry', result['retry'])
        self.assertEqual(result['status'], 'Connected as workspace@example.test · Gmail inbox previews')

    def test_messages_setup_guidance_routes_only_to_configured_imessage(self):
        result = self.run_script(r"""
 const calls=[], focused=[], rows=[];
 const bridge={messageHandlers:{canvasAssignment:{postMessage(q){calls.push(q);}}}};
 for(const routes of ["messages-route", "sms"]) {
   const p=await boot(bridge,routes);
   const need=p.get("setup-need"), guidance=p.get("setup-need-guidance");
   p.get("setup-messages-status").focus=()=>focused.push("messages");
   p.get("setup-sms").focus=()=>focused.push("sms");
   const shown=!p.get("setup-needs").hidden;
   if(shown) {
     p.get("account-setup").hidden=false;
     need.value="messages";
     need.listeners.change();
     guidance.children[1]?.listeners.click();
   }
   rows.push({shown,note:guidance.children[0]?.textContent});
 }
 process.stdout.write(JSON.stringify({calls,focused,rows}));
""")
        self.assertEqual(result['calls'], [])
        self.assertEqual(result['focused'], ['messages'])
        self.assertTrue(result['rows'][0]['shown'])
        self.assertIn('configured iMessage conversation', result['rows'][0]['note'])
        self.assertIn('Unavailable in this build: Apple Messages', result['rows'][1]['note'])
        self.assertIn('needs a verified iMessage transport', result['rows'][1]['note'])

    def test_workspace_guidance_links_to_combined_setup_without_connecting(self):
        result = self.run_script(r"""
 const calls=[], routes=[], guidanceMessages=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){calls.push(request);}}}},
                    "canvas google-workspace workspace-gmail-inbox");
 const need=p.get("setup-need"), target=p.get("setup-workspace-status");
 target.focus=()=>routes.push(need.value);
 const guidance=p.get("setup-need-guidance");
 for(const purpose of ["professor","day","inbox"]){
   need.value=purpose;
   need.listeners.change();
   guidanceMessages.push(guidance.children[0].textContent);
   const link=guidance.children.find(child=>child.textContent==="Go to Google Workspace setup");
   if(link) link.listeners.click();
 }
 process.stdout.write(JSON.stringify({routes,calls,guidanceMessages}));
""")
        self.assertEqual(result['routes'], ['inbox'])
        self.assertEqual(result['calls'], [])
        self.assertIn('permissions needed to find instructors', result['guidanceMessages'][0])

    def test_workspace_setup_drops_grants_outside_its_configured_purposes(self):
        result = self.run_script(r"""
 const calls=[];
 let grants=["calendar-read","gmail-inbox"];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request.workspace_action);
   if(request.workspace_action==="status")
     return {phase:"connected",generation:3,email:"calendar@example.test",granted_purposes:grants};
   return {profile:"workspace-calendar-preview-v1",account_label:"calendar@example.test",usable_complete:true,rows:[]};
 }}}},"google-workspace workspace-calendar-read");
 const check=p.get("setup-workspace-status"), read=p.get("setup-workspace-read-calendar");
 const field=p.get("setup-workspace-feedback");
 await check.listeners.click();
 const refused={disabled:read.disabled,text:field.textContent};
 await read.listeners.click();
 grants=["calendar-read","calendar-read"];
 await check.listeners.click();
 const duplicateBlocked=read.disabled;
 await read.listeners.click();
 grants=["calendar-read"];
 await check.listeners.click();
 await read.listeners.click();
 process.stdout.write(JSON.stringify({refused,duplicateBlocked,calls,final:field.textContent}));
""")
        self.assertTrue(result['refused']['disabled'])
        self.assertNotIn('Connected as', result['refused']['text'])
        self.assertTrue(result['duplicateBlocked'])
        self.assertEqual(result['calls'], ['status', 'status', 'status', 'read-calendar'])
        self.assertIn('calendar@example.test', result['final'])

    def test_workspace_consent_can_include_sender_before_canvas_is_selected(self):
        result = self.run_script(r"""
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(){
   return {phase:"connected",generation:3,email:"reader@example.test",
     requested_purposes:["gmail-inbox","gmail-send"],granted_purposes:["gmail-inbox","gmail-send"]};
 }}}},"google-workspace workspace-gmail-inbox workspace-consent-gmail-send");
 await p.get("setup-workspace-status").listeners.click();
 p.run("showAccountAccessInChat()");
 process.stdout.write(JSON.stringify({
   inboxReady:!p.get("setup-workspace-preview-inbox").disabled,
   hasSendStatus:p.get("chat-transcript").textContent.includes("Check Gmail sending status"),
   hasSendActivity:p.get("chat-transcript").textContent.includes("Show Gmail send activity")
 }));
""")
        self.assertEqual(result, {'inboxReady': True, 'hasSendStatus': True, 'hasSendActivity': False})

    def test_workspace_inbox_only_build_hides_calendar_read(self):
        result = self.run_script(r"""
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){calls.push(request);}}}},
                    "google-workspace workspace-gmail-inbox");
 const calendar=p.get("setup-workspace-read-calendar");
 await calendar.listeners.click();
 process.stdout.write(JSON.stringify({calls,calendar:calendar.hidden,
   inbox:p.get("setup-workspace-preview-inbox").hidden}));
""")
        self.assertEqual(result, {'calls': [], 'calendar': True, 'inbox': False})

    def test_workspace_failed_status_blocks_previews_until_grant_is_rechecked(self):
        result = self.run_script(r"""
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request.workspace_action);
   if(calls.length===2) throw new Error("bridge unavailable");
   return {phase:"connected",generation:3,email:"reader@example.test",granted_purposes:["gmail-inbox"]};
 }}}},"google-workspace workspace-gmail-inbox");
 const status=p.get("setup-workspace-status"), preview=p.get("setup-workspace-preview-inbox");
 await preview.listeners.click();
 await status.listeners.click();
 const initiallyAvailable=!preview.disabled;
 await status.listeners.click();
 const blocked=preview.disabled;
 await preview.listeners.click();
 await status.listeners.click();
 process.stdout.write(JSON.stringify({calls,initiallyAvailable,blocked,restored:!preview.disabled}));
""")
        self.assertEqual(result, {"calls": ["status", "status", "status"],
                                  "initiallyAvailable": True, "blocked": True, "restored": True})

    def test_setup_calendar_date_edit_retires_the_previous_review(self):
        rows = self.run_script(r"""
 const rows=[],day="2030-03-10",zone="America/Chicago",account="reader@example.test";
 for(const connector of ["workspace","standalone"]){
   for(const mode of ["during","after"]){
     const calls=[],entered=deferred(),release=deferred();
     const p=await boot({messageHandlers:{canvasAssignment:{async postMessage(q){
       calls.push(q);
       if(q.workspace_action==="status")return {phase:"connected",email:account,generation:3,granted_purposes:["calendar-read"]};
       if(mode==="during"){entered.resolve();await release.promise;}
       return connector==="workspace" ? {
         profile:"workspace-calendar-preview-v1",account_label:account,usable_complete:true,
         requested_day:day,day_zone:zone,rows:[{title:"Reviewed fixture",timing:{kind:"instant",start:day+"T15:00:00Z",end:day+"T16:00:00Z"}}]
       } : {profile:"calendar-primary-window-v1",account_label:account,calendar_zone:zone,usable_complete:true,
         requested_day:day,day_zone:zone,candidates:[{title:"Reviewed fixture",blocks_time:true,
           timing:{kind:"instant",start:day+"T15:00:00Z",end:day+"T16:00:00Z"}}]};
     }}}},connector==="workspace"?"google-workspace workspace-calendar-read":"google-calendar");
     const isWorkspace=connector==="workspace";
     const field=p.get(isWorkspace?"setup-workspace-calendar-day":"calendar-day");
     const button=p.get(isWorkspace?"setup-workspace-read-calendar-day":"calendar-read-day");
     const feedback=p.get(isWorkspace?"setup-workspace-feedback":"setup-calendar-feedback");
     field.value=day;
     if(isWorkspace)await p.get("setup-workspace-status").listeners.click();
     const pending=button.listeners.click();
     if(mode==="during")await entered.promise;else await pending;
     const rendered=feedback.textContent.includes(day);
     for(const value of ["2030-03-11",day]){
       field.value=value;
       field.listeners.input?.();
     }
     if(mode==="during"){release.resolve();await pending;}
     const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
     const compare=walk(chat).find(n=>n._text==="Compare with my reviewed plan");
     rows.push({connector,mode,rendered,visible:feedback.textContent.includes(day),
       chatPreview:chat.textContent.includes("Reviewed fixture"),
       comparisonHidden:isWorkspace || p.get("setup-calendar-plan").hidden, compareDisabled:compare?compare.disabled:null,
       readCount:calls.filter(q=>q.day===day).length});
   }
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(connector=row['connector'], mode=row['mode']):
                stale_chat = row['connector']=='standalone' and row['mode']=='after'
                self.assertEqual(row['rendered'], row['mode']=='after')
                self.assertFalse(row['visible'])
                self.assertEqual(row['chatPreview'], stale_chat)
                self.assertTrue(row['comparisonHidden'])
                self.assertEqual(row['compareDisabled'], True if stale_chat else None)
                self.assertEqual(row['readCount'], 1)

    def test_workspace_setup_dated_preview_is_scoped_to_current_approved_account_and_day(self):
        rows = self.run_script(r"""
 const out=[], day="2030-03-10", zone="America/Chicago", account="reader@example.test";
 for(const mode of ["exact","before-status","inbox-only","no-grant","invalid-date","invalid-native","canceled","wrong-day","late-date","late-account","late-setup"]){
   const calls=[], entered=deferred(), release=deferred();
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage:async q=>{
     calls.push(q);
     if(q.workspace_action==="status")return {phase:"connected",email:account,generation:9,
       requested_purposes:mode==="no-grant"?["gmail-inbox","calendar-read"]:mode==="inbox-only"?["gmail-inbox"]:["calendar-read"],
       granted_purposes:["inbox-only","no-grant"].includes(mode)?["gmail-inbox"]:["calendar-read"]};
     if(mode.startsWith("late-")){entered.resolve();await release.promise;}
     if(mode==="invalid-native")return {phase:"invalid-day"};
     if(mode==="canceled")return {phase:"preview-canceled"};
     if(mode==="late-account")return {phase:"account-changed"};
     return {profile:"workspace-calendar-preview-v1",account_label:account,usable_complete:true,
       requested_day:mode==="wrong-day"?"2030-03-11":day,day_zone:zone,
       rows:[{title:"Reviewed date event",timing:{kind:"instant",start:day+"T15:00:00Z",end:day+"T16:00:00Z"}}]};
   }}}},mode==="inbox-only"?"google-workspace workspace-gmail-inbox":
     mode==="no-grant"?"google-workspace workspace-gmail-inbox workspace-calendar-read":"google-workspace workspace-calendar-read");
   const date=p.get("setup-workspace-calendar-day"), button=p.get("setup-workspace-read-calendar-day");
   date.value=mode==="invalid-date"?"2030-02-30":day;
   if(mode!=="before-status")await p.get("setup-workspace-status").listeners.click();
   const pending=button.listeners.click?.();
   if(mode.startsWith("late-") && calls.some(q=>q.workspace_action==="read-calendar-day")){
     await entered.promise;
     if(mode==="late-setup")await p.get("skip-account-setup").listeners.click();
     else date.value="2030-03-11";
     release.resolve();
   }
   await pending;
   out.push({mode,calls,hidden:p.get("setup-workspace-dated-calendar").hidden,
     disabled:button.disabled, feedback:p.get("setup-workspace-feedback").textContent});
 }
 process.stdout.write(JSON.stringify(out));
""")
        self.assertEqual(len(rows), 11)
        for row in rows:
            mode = row["mode"]
            with self.subTest(mode=mode):
                self.assertEqual(row["hidden"], mode == "inbox-only")
                checks = [] if mode == "before-status" else [{"workspace_action": "status"}]
                expected = {"workspace_action": "read-calendar-day", "workspace_account": "reader@example.test",
                            "workspace_generation": 9, "day": "2030-03-10"}
                reads = [] if mode in ("before-status", "inbox-only", "no-grant", "invalid-date") else [expected]
                self.assertEqual(row["calls"], checks + reads, row)
                self.assertEqual("Reviewed date event" in row["feedback"], mode == "exact")
                self.assertEqual("account or connection changed" in row["feedback"], mode == "late-account")
                if mode in ("late-account", "wrong-day"):
                    self.assertTrue(row["disabled"])

    def test_workspace_setup_reports_partial_grants(self):
        result = self.run_script(r"""
 const calls=[];
 const bridge={messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request);
   if(request.workspace_action === "disconnect") return {phase:"disconnected"};
   if(request.workspace_action !== "status") return {profile:"canvas-connection-message-v1",message:"Workspace review canceled."};
   return {phase:"connected",generation:3,email:"workspace@example.test",granted_purposes:["calendar-read"],requested_purposes:["gmail-inbox","calendar-read"]};
 }}}};
 const absent=await boot(bridge,"google-calendar");
 const p=await boot(bridge,"google-workspace workspace-gmail-inbox workspace-calendar-read");
 await p.get("setup-workspace-status").listeners.click();
 const status=p.get("setup-workspace-feedback").textContent;
 const inbox=p.get("setup-workspace-preview-inbox"), calendar=p.get("setup-workspace-read-calendar");
 const available={inbox:!inbox.disabled,calendar:!calendar.disabled,
   connect:!p.get("setup-workspace-connect").disabled};
 await inbox.listeners.click();
 await p.get("setup-workspace-connect").listeners.click();
 await p.get("setup-workspace-disconnect").listeners.click();
 process.stdout.write(JSON.stringify({calls, status, available, description:p.get("setup-google-description").textContent, readsDisabled:inbox.disabled && calendar.disabled,
   reconnect:!p.get("setup-workspace-connect").disabled, hidden:absent.get("setup-workspace").hidden,
   visible:!p.get("setup-workspace").hidden && !p.get("setup-google-group").hidden,
   feedback:p.get("setup-workspace-feedback").textContent}));
""")
        self.assertTrue(result['hidden'])
        self.assertTrue(result['visible'])
        self.assertIn('Choose one Google account for Workspace', result['description'])
        self.assertEqual(result['available'], {'inbox': False, 'calendar': True, 'connect': False})
        self.assertEqual(result['calls'], [{'workspace_action': 'status'},
                                          {'workspace_action': 'disconnect', 'workspace_account': 'workspace@example.test',
                                           'workspace_generation': 3}])
        self.assertTrue(result['readsDisabled'])
        self.assertTrue(result['reconnect'])
        self.assertEqual(result['feedback'], 'Google Workspace is disconnected.')
        self.assertIn('Connected as workspace@example.test · Calendar reading · Access not granted: Gmail inbox previews',
                      result['status'])
        self.assertIn('disconnect this Workspace session, then connect again', result['status'])

    def test_workspace_disconnect_rebinds_after_stale_or_canceled_review(self):
        rows = self.run_script(r"""
 const out=[];
 for(const mode of ["changed","canceled","unavailable"]){
   const calls=[];
   let generation=3;
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(q.workspace_action==="status")return {phase:"connected",generation,email:"reader@example.test",
       requested_purposes:["calendar-read","gmail-inbox"],granted_purposes:["calendar-read"]};
     if(generation===4)return {phase:"disconnected"};
     if(mode==="changed")return {phase:"account-changed"};
     if(mode==="canceled")return {profile:"canvas-connection-message-v1",message:"Workspace review canceled."};
     throw Error("bridge failed");
   }}}},"google-workspace workspace-calendar-read workspace-gmail-inbox");
   const status=p.get("setup-workspace-status"), disconnect=p.get("setup-workspace-disconnect");
   await status.listeners.click();
   await disconnect.listeners.click();
   const disabled=disconnect.disabled, feedback=p.get("setup-workspace-feedback").textContent;
   await disconnect.listeners.click();
   generation=4;
   await status.listeners.click();
   const refreshed=!disconnect.disabled;
   await disconnect.listeners.click();
   out.push({mode,calls,disabled,feedback,refreshed,connect:!p.get("setup-workspace-connect").disabled});
 }
 process.stdout.write(JSON.stringify(out));
""")
        self.assertEqual(len(rows), 3)
        for row in rows:
            with self.subTest(mode=row["mode"]):
                self.assertEqual(row["calls"], [
                    {"workspace_action": "status"},
                    {"workspace_action": "disconnect", "workspace_account": "reader@example.test",
                     "workspace_generation": 3},
                    {"workspace_action": "status"},
                    {"workspace_action": "disconnect", "workspace_account": "reader@example.test",
                     "workspace_generation": 4},
                ])
                self.assertTrue(row["disabled"])
                self.assertTrue(row["refreshed"])
                self.assertTrue(row["connect"])
                self.assertEqual("connection changed" in row["feedback"], row["mode"] == "changed")

    def test_workspace_previews_wait_for_pending_account_switch(self):
        result = self.run_script(r"""
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   const action=request.workspace_action;
   calls.push(action);
   if(action==="disconnect") return {phase:"disconnected"};
   if(action==="connect") return {phase:"awaiting-consent"};
   return {phase:"connected",generation:3,email:"reader@example.test",granted_purposes:["gmail-inbox"]};
 }}}},"google-workspace workspace-gmail-inbox workspace-calendar-read");
 const inbox=p.get("setup-workspace-preview-inbox"), calendar=p.get("setup-workspace-read-calendar");
 await p.get("setup-workspace-status").listeners.click();
 await p.get("setup-workspace-disconnect").listeners.click();
 await p.get("setup-workspace-connect").listeners.click();
 const pending=inbox.disabled && calendar.disabled;
 await inbox.listeners.click();
 await p.run("window.onFocus()");
 process.stdout.write(JSON.stringify({calls,pending,restored:!inbox.disabled && calendar.disabled}));
""")
        self.assertEqual(result, {'calls': ['status', 'disconnect', 'connect', 'status'], 'pending': True, 'restored': True})

    def test_workspace_canceled_account_review_does_not_restore_stale_preview(self):
        row = self.run_script(r"""
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request.workspace_action);
   if(request.workspace_action==="disconnect")
     return {profile:"canvas-connection-message-v1",message:"Workspace review canceled."};
   return {phase:"connected",generation:3,email:"reader@example.test",granted_purposes:["gmail-inbox"]};
 }}}},"google-workspace workspace-gmail-inbox");
 const preview=p.get("setup-workspace-preview-inbox");
 await p.get("setup-workspace-status").listeners.click();
 await p.get("setup-workspace-disconnect").listeners.click();
 const blocked=preview.disabled;
 await preview.listeners.click();
 await p.get("setup-workspace-status").listeners.click();
 process.stdout.write(JSON.stringify({calls,blocked,restored:!preview.disabled}));
""")
        self.assertEqual(row, {"calls": ["status", "disconnect", "status"], "blocked": True, "restored": True})

    def test_workspace_canceled_disconnect_keeps_pending_browser_return(self):
        result = self.run_script(r"""
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   const action=request.workspace_action;
   calls.push(action);
   if(action==="connect") return {phase:"awaiting-consent"};
   if(action==="cancel-sign-in") return {profile:"canvas-connection-message-v1",message:"Workspace review canceled."};
   return {phase:"connected",generation:3,email:"reader@example.test",granted_purposes:["gmail-inbox"]};
 }}}},"google-workspace workspace-gmail-inbox workspace-calendar-read");
 await p.get("setup-workspace-connect").listeners.click();
 const disconnect=p.get("setup-workspace-disconnect");
 const pendingLabel=disconnect.textContent;
 await disconnect.listeners.click();
 const continuedLabel=disconnect.textContent;
 await p.run("window.onFocus()");
 await p.run("window.onFocus()");
 process.stdout.write(JSON.stringify({calls,pendingLabel,continuedLabel,connectedLabel:disconnect.textContent,
   text:p.get("setup-workspace-feedback").textContent}));
""")
        self.assertEqual(result['calls'], ['connect', 'cancel-sign-in', 'status'])
        self.assertEqual(result['pendingLabel'], 'Cancel Google Workspace sign-in')
        self.assertEqual(result['continuedLabel'], 'Cancel Google Workspace sign-in')
        self.assertEqual(result['connectedLabel'], 'Disconnect Google Workspace')
        self.assertIn('Connected as reader@example.test', result['text'])

    def test_workspace_reopen_preserves_pending_consent_if_status_fails(self):
        result = self.run_script(r"""
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request.workspace_action);
   if(calls.length===1) return {phase:"awaiting-consent"};
   if(calls.length===2) throw new Error("bridge unavailable");
   return {phase:"connected",generation:3,email:"reader@example.test",granted_purposes:["gmail-inbox"]};
 }}}},"google-workspace workspace-gmail-inbox");
 const connect=p.get("setup-workspace-connect"), inbox=p.get("setup-workspace-preview-inbox");
 await connect.listeners.click();
 p.get("skip-account-setup").listeners.click();
 await p.get("open-account-setup").listeners.click();
 const blocked=connect.disabled && inbox.disabled;
 await p.run("window.onFocus()");
 process.stdout.write(JSON.stringify({calls,blocked,restored:!inbox.disabled}));
""")
        self.assertEqual(result, {'calls': ['connect', 'status', 'status'], 'blocked': True, 'restored': True})

    def test_stale_workspace_status_cannot_create_a_pending_sign_in(self):
        result = self.run_script(r"""
 const calls=[], prior=deferred();
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
   calls.push(q.workspace_action);
   if(calls.length===1)return prior.promise;
   if(calls.length===2)throw new Error("Current connection status unavailable");
   return {phase:"connected",generation:8,email:"current@example.test",granted_purposes:["gmail-inbox"]};
 }}}},"google-workspace workspace-gmail-inbox");
 const status=p.get("setup-workspace-status"), connect=p.get("setup-workspace-connect");
 const disconnect=p.get("setup-workspace-disconnect"), inbox=p.get("setup-workspace-preview-inbox");
 const old=status.listeners.click();
 p.get("skip-account-setup").listeners.click();
 await p.get("open-account-setup").listeners.click();
 prior.resolve({phase:"awaiting-consent"});
 await old;
 await p.run("window.onFocus()");
 const stale={calls:[...calls],connectBlocked:connect.disabled,previewBlocked:inbox.disabled,label:disconnect.textContent,
              text:p.get("setup-workspace-feedback").textContent};
 await status.listeners.click();
 process.stdout.write(JSON.stringify({stale,calls,recovered:!inbox.disabled}));
""")
        self.assertEqual(result['stale'], {'calls':['status','status'],'connectBlocked':False,
            'previewBlocked':True,'label':'Disconnect Google Workspace','text':'Google Workspace status is unavailable.'})
        self.assertEqual(result['calls'], ['status','status','status'])
        self.assertTrue(result['recovered'])

    def test_workspace_connect_acknowledgment_after_setup_closes(self):
        result = self.run_script(r"""
 const calls=[], started=deferred();
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request.workspace_action);
   if(calls.length===1) return started.promise;
   if(calls.length===2) throw new Error("bridge unavailable");
   return {phase:"connected",generation:3,email:"reader@example.test",granted_purposes:["gmail-inbox"]};
 }}}},"google-workspace workspace-gmail-inbox");
 const connect=p.get("setup-workspace-connect"), inbox=p.get("setup-workspace-preview-inbox");
 const opening=connect.listeners.click();
 p.get("skip-account-setup").listeners.click();
 started.resolve({phase:"awaiting-consent"});
 await opening;
 await p.get("open-account-setup").listeners.click();
 const blocked=connect.disabled && inbox.disabled;
 await p.run("window.onFocus()");
 process.stdout.write(JSON.stringify({calls,blocked,restored:!inbox.disabled}));
""")
        self.assertEqual(result, {'calls': ['connect', 'status', 'status'], 'blocked': True, 'restored': True})

    def test_workspace_reopen_during_exchange_waits_for_terminal_status(self):
        result = self.run_script(r"""
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request.workspace_action);
   if(calls.length===1) return {phase:"awaiting-consent"};
   if(calls.length===2) return {phase:"exchanging"};
   return {phase:"connected",generation:3,email:"reader@example.test",granted_purposes:["gmail-inbox"]};
 }}}},"google-workspace workspace-gmail-inbox workspace-calendar-read");
 const connect=p.get("setup-workspace-connect"), feedback=p.get("setup-workspace-feedback");
 await connect.listeners.click();
 p.get("skip-account-setup").listeners.click();
 await p.get("open-account-setup").listeners.click();
 const exchanging=feedback.textContent, connectDisabled=connect.disabled;
 await connect.listeners.click();
 await p.run("window.onFocus()");
 await p.run("window.onFocus()");
 process.stdout.write(JSON.stringify({calls,exchanging,connectDisabled,status:feedback.textContent}));
""")
        self.assertEqual(result['calls'], ['connect', 'status', 'status'])
        self.assertEqual(result['exchanging'], 'Verifying your Google authorization…')
        self.assertTrue(result['connectDisabled'])
        self.assertIn('Connected as reader@example.test', result['status'])

    def test_workspace_incomplete_browser_sign_in_offers_reconnect(self):
        result = self.run_script(r"""
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request.workspace_action);
   return {phase:request.workspace_action==="connect" ? "awaiting-consent" : "disconnected"};
 }}}},"google-workspace workspace-gmail-inbox workspace-calendar-read");
 const connect=p.get("setup-workspace-connect");
 await connect.listeners.click();
 await p.run("window.onFocus()");
 await p.run("window.onFocus()");
 process.stdout.write(JSON.stringify({calls,disabled:connect.disabled,
   status:p.get("setup-workspace-feedback").textContent}));
""")
        self.assertEqual(result['calls'], ['connect', 'status'])
        self.assertFalse(result['disabled'])
        self.assertIn('Choose Connect Google Workspace to try again', result['status'])

    def test_workspace_browser_return_checks_connection_automatically(self):
        result = self.run_script(r"""
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request.workspace_action);
   if(request.workspace_action==="connect") return {phase:"awaiting-consent"};
   return {phase:"connected",generation:3,email:"reader@example.test",granted_purposes:["gmail-inbox"]};
 }}}},"google-workspace workspace-gmail-inbox workspace-calendar-read");
 await p.run("window.onFocus()");
 await p.get("setup-workspace-connect").listeners.click();
 p.run('let fixtureClock=900000;Date=class extends Date {static now(){return fixtureClock;}};');
 p.run('briefingRefresh={refreshOnReturn:true,awaySince:0};');
 await p.run("window.onFocus()");
 await p.run("window.onFocus()");
 await flush();
 const briefings=p.calls.filter(q=>q.cmd==="local-day-briefing").length;
 process.stdout.write(JSON.stringify({calls,briefings,text:p.get("setup-workspace-feedback").textContent}));
""")
        self.assertEqual(result['calls'], ['connect', 'status'])
        self.assertEqual(result['briefings'], 0)
        self.assertIn('Connected as reader@example.test', result['text'])

    def test_workspace_browser_return_during_reopened_status_is_rechecked(self):
        result = self.run_script(r"""
 const calls=[], first=deferred(), reopened=deferred();
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request.workspace_action);
   if(calls.length===1) return {phase:"awaiting-consent"};
   if(calls.length===2) return first.promise;
   if(calls.length===3) return reopened.promise;
   return {phase:"connected",generation:9,email:"current@example.test",granted_purposes:["gmail-inbox"]};
 }}}},"google-workspace workspace-gmail-inbox");
 const preview=p.get("setup-workspace-preview-inbox");
 await p.get("setup-workspace-connect").listeners.click();
 const pending=p.run("window.onFocus()");
 p.get("skip-account-setup").listeners.click();
 await p.get("open-account-setup").listeners.click();
 first.resolve({phase:"connected",generation:3,email:"old@example.test",granted_purposes:["gmail-inbox"]});
 await new Promise(resolve=>setImmediate(resolve));
 const blocked=preview.disabled;
 await p.run("window.onFocus()");
 await p.run("window.onFocus()");
 reopened.resolve({phase:"awaiting-consent"});
 await pending;
 process.stdout.write(JSON.stringify({calls,blocked,enabled:!preview.disabled,
   text:p.get("setup-workspace-feedback").textContent}));
""")
        self.assertEqual(result['calls'], ['connect', 'status', 'status', 'status'])
        self.assertTrue(result['blocked'])
        self.assertTrue(result['enabled'])
        self.assertIn('current@example.test', result['text'])
        self.assertNotIn('old@example.test', result['text'])

    def test_workspace_closed_panel_decline_retires_queued_browser_check(self):
        result = self.run_script(r"""
 const calls=[], first=deferred(), reopened=deferred();
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request.workspace_action);
   if(calls.length===1 || calls.length===4 && request.workspace_action==="connect")
     return {phase:"awaiting-consent"};
   if(calls.length===2) return first.promise;
   if(calls.length===3) return reopened.promise;
   return {phase:"connected",generation:9,email:"current@example.test",granted_purposes:["calendar-read"]};
 }}}},"google-workspace workspace-gmail-inbox workspace-calendar-read");
 const connect=p.get("setup-workspace-connect");
 const inbox=p.get("setup-workspace-preview-inbox"), calendar=p.get("setup-workspace-read-calendar");
 await connect.listeners.click();
 const pending=p.run("window.onFocus()");
 p.get("skip-account-setup").listeners.click();
 await p.get("open-account-setup").listeners.click();
 first.resolve({phase:"awaiting-consent"});
 await new Promise(resolve=>setImmediate(resolve));
 await p.run("window.onFocus()");
 reopened.resolve({phase:"consent-declined"});
 await pending;
 const declined=inbox.disabled && calendar.disabled && !connect.disabled;
 const recovery=p.get("setup-workspace-feedback").textContent;
 await connect.listeners.click();
 await p.run("window.onFocus()");
 process.stdout.write(JSON.stringify({calls,declined,recovery,inboxDisabled:inbox.disabled,calendarEnabled:!calendar.disabled}));
""")
        self.assertEqual(result, {
            'calls': ['connect', 'status', 'status', 'connect', 'status'],
            'declined': True, 'recovery': 'Google Workspace consent was declined. Choose Connect Google Workspace to try again.', 'inboxDisabled': True, 'calendarEnabled': True,
        })

    def test_workspace_expiry_on_reopen_requires_new_consent(self):
        result = self.run_script(r"""
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request.workspace_action);
   if(request.workspace_action==="connect") return {phase:"awaiting-consent"};
   if(calls.length===1) return {phase:"connected",generation:3,email:"reader@example.test",
     granted_purposes:["gmail-inbox","calendar-read"]};
   return {phase:"expired"};
 }}}},"google-workspace workspace-gmail-inbox workspace-calendar-read");
 const open=p.get("open-account-setup"), close=p.get("skip-account-setup");
 const inbox=p.get("setup-workspace-preview-inbox"), calendar=p.get("setup-workspace-read-calendar");
 const connect=p.get("setup-workspace-connect");
 await open.listeners.click();
 const active=!inbox.disabled && !calendar.disabled;
 close.listeners.click();
 await open.listeners.click();
 const needsConsent=inbox.disabled && calendar.disabled && !connect.disabled;
 const message=p.get("setup-workspace-feedback").textContent;
 await connect.listeners.click();
 process.stdout.write(JSON.stringify({calls,active,needsConsent,message}));
""")
        self.assertEqual(result, {
            'calls': ['status', 'status', 'connect'],
            'active': True,
            'needsConsent': True,
            'message': 'Google Workspace access expired. Choose Connect Google Workspace to sign in again.',
        })

    def test_workspace_reopen_blocks_old_preview_while_discord_check_runs(self):
        result = self.run_script(r"""
 const checking=deferred(), calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
   if(q.discord_action==="begin") return {phase:"awaiting-consent"};
   if(q.discord_action==="check") return checking.promise;
   calls.push(q.workspace_action);
   return {phase:"connected",generation:3,email:"reader@example.test",granted_purposes:["gmail-inbox"]};
 }}}},"discord-test google-workspace workspace-gmail-inbox");
 const preview=p.get("setup-workspace-preview-inbox");
 await p.get("setup-workspace-status").listeners.click();
 await p.get("setup-discord-connect").listeners.click();
 p.get("skip-account-setup").listeners.click();
 const reopening=p.get("open-account-setup").listeners.click();
 const blocked=preview.disabled;
 await preview.listeners.click();
 checking.resolve({phase:"authorized"});
 await reopening;
 process.stdout.write(JSON.stringify({calls,blocked,restored:!preview.disabled}));
""")
        self.assertEqual(result, {"calls": ["status", "status"], "blocked": True, "restored": True})

    def test_workspace_setup_label_handoff_rechecks_the_exact_inbox_account(self):
        rows = self.run_script(r"""
 const out=[],account="reader@example.test";
 for (const mode of ["exact","new-generation","new-account","retry-exact","retry-generation","retry-account","retry-no-scope","no-scope","unconfigured"]) {
   const calls=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(q.workspace_action==="status" && calls.length===2 && mode.startsWith("retry-")){
       return {profile:"canvas-connection-message-v1",message:"Google Workspace request is unavailable."};
     }
     if(q.workspace_action==="status")return {phase:"connected",
       email:calls.length>1 && ["new-account","retry-account"].includes(mode)?"replacement@example.test":account,
       generation:calls.length>1 && ["new-generation","retry-generation"].includes(mode)?4:3,
       requested_purposes:mode==="unconfigured"?["calendar-read"]:["gmail-inbox","calendar-read"],
       granted_purposes:(calls.length>1 && mode==="retry-no-scope" || ["no-scope","unconfigured"].includes(mode))?["calendar-read"]:["gmail-inbox"]};
     return {phase:"preview-canceled"};
   }}}},mode==="unconfigured"?"google-workspace workspace-calendar-read":"google-workspace workspace-gmail-inbox workspace-calendar-read");
   const label=p.get("setup-workspace-preview-label");
   if(label.listeners.click)await label.listeners.click();
   const before=calls.length;
   await p.get("setup-workspace-status").listeners.click();
   if(label.listeners.click)await label.listeners.click();
   const after=calls.length;
   const title=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const retry=walk(title).find(n=>n._text==="Retry Workspace status");
   if(retry)await retry.listeners.click();
   const review=walk(title).find(n=>n._text==="Review Gmail label selection");
   if(review)await review.listeners.click();
   out.push({mode,calls,before,after,offered:Boolean(review),retried:Boolean(retry),hidden:label.hidden===true,
     text:title.textContent});
 }
 process.stdout.write(JSON.stringify(out));
""")
        for row in rows:
            with self.subTest(mode=row['mode']):
                mode = row['mode']
                self.assertEqual(row['before'], 0)
                self.assertEqual(row['hidden'], mode=='unconfigured')
                self.assertEqual(row['offered'], mode in ('exact','retry-exact'))
                self.assertEqual(row['retried'], mode.startswith('retry-'))
                count = 1 if mode in ('no-scope','unconfigured') else 2
                self.assertEqual(row['after'], count)
                expected = [{'workspace_action':'status'}] * (count + mode.startswith('retry-'))
                if mode in ('exact','retry-exact'):
                    expected.append({'workspace_action':'preview-inbox-label',
                                     'workspace_account':'reader@example.test','workspace_generation':3})
                self.assertEqual(row['calls'], expected)
                if mode in ('new-generation','new-account','retry-generation','retry-account','retry-no-scope'):
                    self.assertIn('Workspace inbox connection changed', row['text'])
                    self.assertNotIn('replacement@example.test', row['text'])

    def test_calendar_availability_setup_waits_for_explicit_start_and_uses_exact_connector(self):
        rows = self.run_script(r"""
 const out=[];
 for(const workspace of [true,false]){
   const calls=[];
   const prefix=workspace?"workspace-calendar":"calendar";
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
      calls.push(q);
      return {profile:"calendar-availability-v1",phase:q.calendar_action.endsWith("pause")?"paused":"waiting"};
   }}}},workspace?"google-workspace workspace-calendar-read":"google-calendar");
   const before=calls.length;
   for(const action of ["status","start","pause"])await p.get(prefix+"-availability-"+action).listeners.click();
   const other=p.get((workspace?"calendar":"workspace-calendar")+"-availability-start");
   await other.listeners.click();
   const feedback=p.get(workspace?"setup-workspace-feedback":"setup-calendar-feedback").textContent;
   out.push({workspace,before,calls,feedback,otherHidden:other.hidden});
 }
 process.stdout.write(JSON.stringify(out));
""")
        for row in rows:
            self.assertEqual(row['before'], 0)
            self.assertTrue(row['otherHidden'])
            suffix = {'calendar_change_workspace': True} if row['workspace'] else {}
            self.assertEqual(row['calls'], [dict(calendar_action='availability-' + action, **suffix)
                                           for action in ('status', 'start', 'pause')])
            self.assertEqual(row['feedback'], 'Availability refresh is paused.')

    def test_calendar_refresh_chat_commands_use_only_the_explicit_connector(self):
        rows = self.run_script(r"""
 const out=[];
 for(const mode of ["workspace","standalone","ambiguous","unavailable"]){
   const calls=[];
   const features={workspace:"google-workspace workspace-calendar-read",
     standalone:"google-calendar",ambiguous:"google-calendar google-workspace workspace-calendar-read",
     unavailable:"google-workspace workspace-gmail-inbox"}[mode];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
      calls.push(q);
      return {profile:"calendar-availability-v1",phase:q.calendar_action.endsWith("pause")?"paused":q.calendar_action.endsWith("status")?"partial":"waiting"};
   }}}},features);
   p.get("account-setup").hidden=true;
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   await say("Check Calendar availability refresh.");
   if(mode==="ambiguous")await say("Check Workspace Calendar availability refresh.");
   if(mode==="workspace"||mode==="standalone"){
     await say("Start Calendar availability refresh.");
     await say("Pause Calendar availability refresh.");
   }
   out.push({mode,calls,text:p.get("chat-transcript").textContent,commands:p.calls.map(q=>q.cmd)});
 }
 process.stdout.write(JSON.stringify(out));
""")
        for row in rows:
            mode = row['mode']
            self.assertNotIn('agent-chat', row['commands'])
            if mode in ('workspace','standalone'):
                suffix = {'calendar_change_workspace': True} if mode == 'workspace' else {}
                self.assertEqual(row['calls'], [dict(calendar_action='availability-' + action, **suffix)
                                               for action in ('status', 'start', 'pause')])
                self.assertIn('Availability refresh is paused.', row['text'])
                self.assertIn('Availability is unconfirmed.', row['text'])
            elif mode == 'unavailable':
                self.assertEqual(row['calls'], [])
                self.assertIn('Calendar availability refresh is unavailable', row['text'])
            else:
                self.assertEqual(row['calls'], [{'calendar_action':'availability-status',
                                                'calendar_change_workspace':True}])
                self.assertIn('Choose Workspace Calendar or standalone Calendar.', row['text'])

    def test_calendar_availability_commands_are_discoverable_in_configured_chat_help(self):
        rows = self.run_script(r"""
 const rows=[];
 for (const config of ["canvas","google-calendar","google-workspace workspace-calendar-read",
                      "google-calendar google-workspace workspace-calendar-read"]) {
   const calls=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){calls.push(q);}}}},config);
   p.get("account-setup").hidden=true;
   p.get("chat-text").value="Show chat commands.";
   await p.run("sendChat({preventDefault(){}})");
   rows.push({config,calls,text:p.get("chat-transcript").textContent});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            configured = row["config"] != "canvas"
            self.assertEqual(row["calls"], [])
            for command in ("Start Calendar availability refresh",
                            "Find 30 minutes that fits Calendar and my reviewed plan"):
                self.assertEqual(command in row["text"], configured)

    def test_calendar_chat_connector_choice_is_explicit_exact_and_one_use(self):
        rows = self.run_script(r"""
 const rows=[];
 for (const mode of ["workspace-fit","standalone-start","clear","replace","unrelated","setup"]) {
   const calls=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     if(!q.cancel)calls.push(q);
     return {profile:"calendar-availability-v1",phase:"waiting"};
   }}}},"google-calendar google-workspace workspace-calendar-read");
   p.get("account-setup").hidden=true;
   p.handlers["reviewed-calendar-comparison"]=()=>({
     status:"answered",tool:"day.reviewed",authority:"read-only-tools",reply:"Reviewed",
     history_scope:"explicit host plan; no model or history mutation",effects:[],data:{effects:[],
       planning_window:{start:"2090-02-28T06:00:00Z",end:"2090-03-01T06:00:00Z"},
       proposal:{authority:"proposal-only",blocks:[]}}});
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   const transcript=p.get("chat-transcript"),walk=node=>[node,...node.children.flatMap(walk)];
   const button=label=>walk(transcript).find(node=>node._text===label);
   await say(mode==="workspace-fit"?"Find 30 minutes that fits Calendar and my reviewed plan.":
             "Start Calendar availability refresh.");
   const pair=["Workspace Calendar","Standalone Calendar"].map(button);
   const before=calls.slice(), beforePlan=p.calls.filter(q=>q.cmd==="reviewed-calendar-comparison").length;
   if(mode==="clear")await p.run("clearChat()");
   if(mode==="replace")await say("Check Workspace Calendar availability refresh.");
   if(mode==="unrelated")await say("Show chat commands.");
   if(mode==="setup")await p.get("open-account-setup").listeners.click();
   if(pair.every(Boolean)) {
     await pair[mode==="workspace-fit"?0:1].listeners.click();
     await pair[mode==="workspace-fit"?1:0].listeners.click();
   }
   rows.push({mode,before,beforePlan,offered:pair.every(Boolean),calls,
              retired:pair.every(button=>button?.disabled),
              afterPlan:p.calls.filter(q=>q.cmd==="reviewed-calendar-comparison").length});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(mode=row["mode"]):
                self.assertTrue(row["offered"])
                self.assertTrue(row["retired"])
                self.assertEqual((row["before"], row["beforePlan"]), ([], 0))
                self.assertEqual(row["afterPlan"], 1 if row["mode"] == "workspace-fit" else 0)
                expected = {
                    "workspace-fit": [{
                        "calendar_action": "availability-fit", "calendar_change_workspace": True,
                        "calendar_plan": {
                            "start": "2090-02-28T06:00:00Z", "end": "2090-03-01T06:00:00Z",
                            "blocks": [],
                        },
                    }],
                    "standalone-start": [{"calendar_action": "availability-start"}],
                    "replace": [{"calendar_action": "availability-status", "calendar_change_workspace": True}],
                    "setup": [{"workspace_action": "status"}],
                }
                self.assertEqual(row["calls"], expected.get(row["mode"], []))

    def test_calendar_suggestion_chat_is_a_scoped_snapshot_only_request(self):
        outcome = self.run_script(r"""
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
   calls.push(q);
   return {profile:"calendar-availability-v1",phase:"ready",count:0,
     start:"2090-02-28T06:00:00Z",end:"2090-03-01T06:00:00Z",
     suggestion:{start:"2090-02-28T06:05:00Z",end:"2090-02-28T06:35:00Z"}};
 }}}},"google-workspace workspace-calendar-read");
 p.get("account-setup").hidden=true;
 p.get("chat-text").value="Suggest 30 minutes from Workspace Calendar availability.";
 await p.run("sendChat({preventDefault(){}})");
 process.stdout.write(JSON.stringify({calls,text:p.get("chat-transcript").textContent,commands:p.calls.map(q=>q.cmd)}));
""")
        self.assertEqual(outcome['calls'], [{'calendar_action':'availability-suggest','calendar_change_workspace':True}])
        self.assertNotIn('agent-chat', outcome['commands'])
        self.assertIn('Calendar-only suggestion for the reviewed event types', outcome['text'])
        self.assertIn('Check your other commitments', outcome['text'])

    def test_calendar_suggestion_compares_only_the_current_effect_free_reviewed_plan(self):
        rows = self.run_script(r"""
 const rows=[];
 const start="2090-02-28T06:00:00Z",end="2090-03-01T06:00:00Z";
 const suggestion={start:"2090-02-28T06:05:00Z",end:"2090-02-28T06:35:00Z"};
 for(const mode of ["overlap","touching","foreign-window","effect","empty","clear"]){
   const calls=[], entered=deferred(), held=deferred();
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     if(q.cancel)return null;
     calls.push(q);
     return {profile:"calendar-availability-v1",phase:"ready",count:0,start,end,suggestion};
   }}}},"google-workspace workspace-calendar-read");
   p.get("account-setup").hidden=true;
   p.handlers["reviewed-calendar-comparison"]=async ()=>{
     if(mode==="clear"){entered.resolve();await held.promise;}
     const plan={status:"answered",tool:"day.reviewed",authority:"read-only-tools",reply:"Reviewed",
       history_scope:"explicit host plan; no model or history mutation",effects:[],data:{effects:[]}};
     if(mode==="empty"){plan.data.coverage="no reviewed rows selected";return plan;}
     plan.data.planning_window=mode==="foreign-window"?
       {start:"2090-03-01T06:00:00Z",end:"2090-03-02T06:00:00Z"}:{start,end};
     if(mode==="effect")plan.effects=["invalid-effect"];
     plan.data.proposal={authority:"proposal-only",blocks:[{kind:"work",
       start:mode==="touching"?suggestion.end:"2090-02-28T06:10:00Z",end:"2090-02-28T06:45:00Z"}]};
     return plan;
   };
   p.get("chat-text").value="Compare Workspace Calendar suggestion with my reviewed plan.";
   const pending=p.run("sendChat({preventDefault(){}})");
   if(mode==="clear"){await entered.promise;await p.run("clearChat()");held.resolve();}
   await pending;
   rows.push({mode,calls,text:p.get("chat-transcript").textContent,commands:p.calls.map(q=>q.cmd)});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(mode=row['mode']):
                self.assertNotIn('agent-chat', row['commands'])
                self.assertEqual(row['commands'].count('reviewed-calendar-comparison'), 1)
                if row['mode'] == 'clear':
                    self.assertEqual(row['calls'], [])
                    self.assertNotIn('Calendar suggestion', row['text'])
                    continue
                self.assertEqual(row['calls'], [{'calendar_action':'availability-suggest',
                                                'calendar_change_workspace':True}])
                expected = {'overlap':'overlaps 1 block', 'touching':'has no overlap',
                            'foreign-window':'could not be checked', 'effect':'could not be checked',
                            'empty':'No reviewed plan inputs'}
                self.assertIn(expected[row['mode']], row['text'])

    def test_calendar_plan_fit_sends_only_bounded_times_and_checks_the_returned_slot(self):
        rows = self.run_script(r"""
 const rows=[];
 const start="2090-02-28T06:00:00Z",end="2090-03-01T06:00:00Z";
 const block={start:"2090-02-28T06:05:00Z",end:"2090-02-28T06:35:00Z"};
 for(const mode of ["fit","overlap","partial","empty"]){
   const calls=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(mode==="partial")return {profile:"calendar-availability-v1",phase:"partial"};
     return {profile:"calendar-availability-v1",phase:"ready",count:0,start,end,
       suggestion:mode==="overlap"?block:{start:block.end,end:"2090-02-28T07:05:00Z"}};
   }}}},"google-workspace workspace-calendar-read");
   p.get("account-setup").hidden=true;
   p.handlers["reviewed-calendar-comparison"]=()=>({
     status:"answered",tool:"day.reviewed",authority:"read-only-tools",reply:"Reviewed",
     history_scope:"explicit host plan; no model or history mutation",effects:[],data:{effects:[],
       ...(mode==="empty"?{coverage:"no reviewed rows selected"}:{
         planning_window:{start,end},proposal:{authority:"proposal-only",
           blocks:[{kind:"work",title:"Private fixture plan",id:"private-fixture",...block}]}})}});
   p.get("chat-text").value="Find 30 minutes that fits Workspace Calendar and my reviewed plan.";
   await p.run("sendChat({preventDefault(){}})");
   rows.push({mode,calls,text:p.get("chat-transcript").textContent,commands:p.calls.map(q=>q.cmd)});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        expected = {'fit':'Suggested 30-minute window', 'overlap':'fits both sources is unavailable',
                    'partial':'Availability is unconfirmed', 'empty':'Review local plan inputs'}
        packet = dict(calendar_action='availability-fit', calendar_change_workspace=True,
                      calendar_plan=dict(start='2090-02-28T06:00:00Z', end='2090-03-01T06:00:00Z',
                                         blocks=[dict(start='2090-02-28T06:05:00Z', end='2090-02-28T06:35:00Z')]))
        for row in rows:
            self.assertEqual(row['calls'], [] if row['mode'] == 'empty' else [packet])
            self.assertEqual(row['commands'].count('reviewed-calendar-comparison'), 1)
            self.assertNotIn('agent-chat', row['commands'])
            self.assertIn(expected[row['mode']], row['text'])

    def test_calendar_fit_coalesces_bounded_time_ranges_without_dropping_conflicts(self):
        rows = self.run_script(r"""
 const rows=[];
 const start="2090-02-28T06:00:00Z",end="2090-03-01T06:00:00Z";
 const iso=minute=>new Date(Date.parse(start)+minute*60000).toISOString().replace(".000Z","Z");
 for (const mode of ["adjacent","fragmented","invalid"]) {
   const calls=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     return {profile:"calendar-availability-v1",phase:"ready",count:0,start,end,suggestion:null};
   }}}},"google-calendar");
   p.get("account-setup").hidden=true;
   const blocks=Array.from({length:65},(_,i)=>({kind:"work",title:"Synthetic private label",
     start:iso(i*3),end:iso(i*3+(mode==="fragmented"?2:3))})).reverse();
   if(mode==="invalid")blocks.push({kind:"work",start:"invalid",end});
   p.handlers["reviewed-calendar-comparison"]=()=>({
     status:"answered",tool:"day.reviewed",authority:"read-only-tools",reply:"Reviewed",
     history_scope:"explicit host plan; no model or history mutation",effects:[],data:{effects:[],
       planning_window:{start,end},proposal:{authority:"proposal-only",blocks}}});
   p.get("chat-text").value="Find 30 minutes that fits Calendar and my reviewed plan.";
   await p.run("sendChat({preventDefault(){}})");
   rows.push({mode,calls,text:p.get("chat-transcript").textContent});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        adjacent, fragmented, invalid = rows
        self.assertEqual(adjacent["calls"], [{
            "calendar_action": "availability-fit",
            "calendar_plan": {
                "start": "2090-02-28T06:00:00Z", "end": "2090-03-01T06:00:00Z",
                "blocks": [{"start": "2090-02-28T06:00:00Z", "end": "2090-02-28T09:15:00Z"}],
            },
        }])
        self.assertIn("No 30-minute window", adjacent["text"])
        self.assertEqual(fragmented["calls"], [])
        self.assertIn("too many separate time ranges", fragmented["text"])
        self.assertEqual(invalid["calls"], [])
        self.assertIn("Review local plan inputs", invalid["text"])

    def test_calendar_availability_labels_local_times_and_preserves_exact_utc_window(self):
        result = self.run_script(r"""
 process.env.TZ="America/Chicago";
 const window={start:"2090-11-05T06:00:00Z",end:"2090-11-06T06:00:00Z"};
 const slot={start:"2090-11-05T06:45:00Z",end:"2090-11-05T07:15:00Z"};
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
   return {profile:"calendar-availability-v1",phase:"ready",count:0,...window,
     ...(q.calendar_action==="availability-suggest"?{suggestion:slot}:{})};
 }}}},"google-calendar");
 p.get("account-setup").hidden=true;
 const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
 await say("Check Calendar availability refresh.");
 await say("Suggest 30 minutes from Calendar availability.");
 const local=time=>new Intl.DateTimeFormat(undefined,{timeZone:"America/Chicago",
   year:"numeric",month:"short",day:"numeric",hour:"numeric",minute:"2-digit",timeZoneName:"short"}).format(new Date(time));
 process.stdout.write(JSON.stringify({labels:[window.start,window.end,slot.start,slot.end].map(local),
   text:p.get("chat-transcript").textContent}));
""")
        self.assertIn("America/Chicago", result["text"])
        for label in result["labels"]:
            self.assertIn(label, result["text"])
        for exact in ("2090-11-05T06:00:00Z to 2090-11-06T06:00:00Z",
                      "2090-11-05T06:45:00Z to 2090-11-05T07:15:00Z"):
            self.assertIn(exact, result["text"])

    def test_calendar_availability_first_start_offers_setup_only_for_the_selected_connection(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const mode of ["standalone","workspace","unavailable","cleared"]){
   const calls=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(q.calendar_action==="availability-start")return {
       phase:mode==="unavailable"?"availability-unavailable":"availability-connect-required"};
     return null;
   }}}},"google-calendar google-workspace workspace-calendar-read");
   p.get("account-setup").hidden=true;
   const selected=mode==="workspace"?"Workspace":"standalone";
   p.get("chat-text").value="Start "+selected+" Calendar availability refresh.";
   await p.run("sendChat({preventDefault(){}})");
   const entry=p.get("chat-transcript"),walk=node=>[node,...node.children.flatMap(walk)];
   const setup=walk(entry).find(node=>node._text==="Open "+selected+" Calendar setup");
   const before=calls.slice();
   if(mode==="cleared")await p.run("clearChat()");
   if(setup)await setup.listeners.click();
   rows.push({mode,before,calls,offered:Boolean(setup),visible:!p.get("account-setup").hidden});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(mode=row["mode"]):
                workspace = row["mode"] == "workspace"
                start = {"calendar_action": "availability-start"}
                if workspace:
                    start["calendar_change_workspace"] = True
                self.assertEqual(row["before"], [start])
                self.assertEqual(row["offered"], row["mode"] != "unavailable")
                self.assertEqual(row["visible"], row["mode"] in ("standalone", "workspace"))
                self.assertFalse(any(
                    call.get("calendar_action") == "connect" or call.get("workspace_action") == "connect"
                    for call in row["calls"]
                ))

    def test_calendar_refresh_chat_discards_status_after_clear(self):
        outcome = self.run_script(r"""
 const calls=[], entered=deferred(), held=deferred();
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
   calls.push(q);
   if(q.cancel)return null;
   entered.resolve();
   return held.promise;
 }}}},"google-calendar");
 p.get("account-setup").hidden=true;
 p.get("chat-text").value="Check Calendar availability refresh";
 const pending=p.run("sendChat({preventDefault(){}})");
 await entered.promise;
 await p.run("clearChat()");
 held.resolve({profile:"calendar-availability-v1",phase:"ready",start:"2030-03-10T06:00:00Z",
  end:"2030-03-11T06:00:00Z",count:1});
 await pending;
 process.stdout.write(JSON.stringify({calls,text:p.get("chat-transcript").textContent,busy:p.run("chatBusy")}));
""")
        self.assertEqual(outcome['calls'][0], {'calendar_action':'availability-status'})
        self.assertNotIn('blocking intervals', outcome['text'])
        self.assertFalse(outcome['busy'])

    def test_workspace_setup_moves_keyboard_focus_to_new_label_review_without_stealing_it(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const mode of ["preserved","changed"]){
   const check=deferred(),entered=deferred(),seen=[];
   const binding={phase:"connected",email:"reader@example.test",generation:3,requested_purposes:["gmail-inbox"],granted_purposes:["gmail-inbox"]};
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     seen.push(q.workspace_action);
     if(seen.length===2){entered.resolve();return check.promise;}
     return binding;
   }}}},"google-workspace workspace-gmail-inbox");
   const doc=p.run("document"),label=p.get("setup-workspace-preview-label");
   doc.body=new El();
   const other=p.get("chat-clear");
   const priorFocus=El.prototype.focus;
   El.prototype.focus=function(){doc.activeElement=this;};
   try {
     await p.get("setup-workspace-status").listeners.click();
     label.focus();
     const handoff=label.listeners.click();
     await entered.promise;
     (mode==="changed"?other:doc.body).focus();
     check.resolve(binding);
     await handoff;
     rows.push({mode, seen, focus:doc.activeElement._text, kept:doc.activeElement===other});
   } finally {
     El.prototype.focus=priorFocus;
   }
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(rows, [
            {"mode":"preserved", "seen":["status","status"], "focus":"Review Gmail label selection", "kept":False},
            {"mode":"changed", "seen":["status","status"], "focus":"", "kept":True},
        ])

    def test_workspace_setup_preview_states_scope_and_uncertainty_for_empty_results(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const purpose of ["gmail-inbox","calendar-read"]){
   for(const mode of ["partial","complete","replacement"]){
     const seen=[];
     const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
       seen.push(request);
       if(request.workspace_action==="status")return {phase:"connected",generation:3,
         email:"reader@example.test",granted_purposes:[purpose]};
       const account_label=mode==="replacement"?"another@example.test":"reader@example.test";
       if(purpose==="gmail-inbox")return {profile:"gmail-inbox-header-preview-v1",account_label,
         usable_complete:mode==="complete",rows:[]};
       return {profile:"workspace-calendar-preview-v1",account_label,usable_complete:mode==="complete",rows:[]};
     }}}},"google-workspace workspace-gmail-inbox workspace-calendar-read");
     const choice=purpose==="gmail-inbox"?"preview-inbox":"read-calendar";
     await p.get("setup-workspace-status").listeners.click();
     await p.get("setup-workspace-"+choice).listeners.click();
     rows.push({purpose,mode,seen,text:p.get("setup-workspace-feedback").textContent});
   }
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(purpose=row['purpose'], mode=row['mode']):
                self.assertEqual(len(row['seen']), 2)
                self.assertEqual(row['seen'][1]['workspace_account'], 'reader@example.test')
                self.assertEqual(row['seen'][1]['workspace_generation'], 3)
                self.assertNotIn('another@example.test', row['text'])
                if row['mode']=='replacement':
                    self.assertIn('Check Google Workspace connection', row['text'])
                    continue
                self.assertIn('reader@example.test', row['text'])
                if row['purpose']=='gmail-inbox':
                    self.assertIn('Up to five inbox headers', row['text'])
                    if row['mode']=='partial':
                        self.assertIn('No headers were returned on this partial page.', row['text'])
                else:
                    self.assertIn('next 24 hours', row['text'])
                    self.assertIn('Other calendars were outside this review.', row['text'])
                    if row['mode']=='partial':
                        self.assertIn('Availability is unconfirmed.', row['text'])

    def test_workspace_inbox_preview_clears_when_setup_closes(self):
        result = self.run_script(r"""
 const calls=[];
 const response={profile:"gmail-inbox-header-preview-v1",account_label:"reader@example.test",
   usable_complete:false,rows:[{from_header:"Sender",subject_header:"Synthetic subject",
   internal_date:"2026-01-01T00:00:00+00:00"}]};
 const answer=deferred();
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request);
   if(request.workspace_action==="status") return calls.length===1 ?
     {phase:"connected",generation:3,email:"reader@example.test",granted_purposes:["gmail-inbox"]} : {phase:"disconnected"};
   return calls.length === 2 ? response : answer.promise;
 }}}},"google-workspace workspace-gmail-inbox workspace-calendar-read");
 const preview=p.get("setup-workspace-preview-inbox");
 const feedback=p.get("setup-workspace-feedback");
 await p.get("setup-workspace-status").listeners.click();
 await preview.listeners.click();
 const rendered=feedback.textContent;
 const pending=preview.listeners.click();
 p.get("skip-account-setup").listeners.click();
 p.get("open-account-setup").listeners.click();
 answer.resolve(response);
 await pending;
 process.stdout.write(JSON.stringify({calls,rendered,after:feedback.textContent}));
""")
        self.assertEqual(result['calls'], [{'workspace_action': 'status'},
            *[{'workspace_action': 'preview-inbox', 'workspace_account': 'reader@example.test', 'workspace_generation': 3}] * 2,
            {'workspace_action': 'status'}])
        self.assertIn('Synthetic subject', result['rendered'])
        self.assertIn('Partial Gmail inbox preview', result['rendered'])
        self.assertEqual(result['after'], 'Google Workspace is disconnected.')

    def test_workspace_inbox_setup_refuses_non_metadata_rows(self):
        rows = self.run_script(r"""
 const rows=[];
 for (const mode of ["headers","body","long-header","control-header","lone-high","lone-low"]){
   const calls=[], account="reader@example.test";
   const valid={from_header:"Sender",subject_header:"Synthetic subject",internal_date:"2030-01-01T00:00:00Z"};
   const header={...valid};
   if(mode==="body")header.body="Do not admit synthetic body";
   if(mode==="long-header")header.subject_header="S".repeat(401);
   if(mode==="control-header")header.from_header="Sender\nOther";
   if(mode==="lone-high")header.subject_header="Malformed\uD800";
   if(mode==="lone-low")header.from_header="Malformed\uDC00";
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(q.workspace_action==="status")return {phase:"connected",email:account,generation:3,
       requested_purposes:["gmail-inbox"],granted_purposes:["gmail-inbox"]};
     return {profile:"gmail-inbox-header-preview-v1",account_label:account,usable_complete:true,
       rows:[calls.length===2 ? header : valid]};
   }}}},"google-workspace workspace-gmail-inbox");
   const preview=p.get("setup-workspace-preview-inbox");
   await p.get("setup-workspace-status").listeners.click();
   await preview.listeners.click();
   const feedback=p.get("setup-workspace-feedback");
   const row={mode,calls,disabled:preview.disabled,feedback:feedback.textContent};
   if(mode!=="headers"){
     await preview.listeners.click();
     await p.get("setup-workspace-status").listeners.click();
     await preview.listeners.click();
     row.recovered=feedback.textContent;
   }
   rows.push(row);
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 6)
        calls = [dict(workspace_action='status'), dict(workspace_action='preview-inbox',
                 workspace_account='reader@example.test', workspace_generation=3)]
        for row in rows:
            with self.subTest(mode=row['mode']):
                clean = row['mode'] == 'headers'
                self.assertEqual(row['calls'], calls if clean else calls * 2)
                self.assertEqual(row['disabled'], not clean)
                if clean:
                    self.assertIn('Synthetic subject', row['feedback'])
                else:
                    self.assertIn('Could not confirm Google Workspace access', row['feedback'])
                    self.assertNotIn('Synthetic subject', row['feedback'])
                    self.assertIn('Synthetic subject', row['recovered'])

    def test_workspace_preview_requires_account_shown_in_setup(self):
        rows = self.run_script(r"""
 const cases=[
   ["preview-inbox","gmail-inbox","gmail-inbox-header-preview-v1",
    {subject_header:"Replacement private subject",from_header:"Sender",internal_date:"2026-01-01T00:00:00Z"}],
   ["read-calendar","calendar-read","workspace-calendar-preview-v1",
    {title:"Replacement private event",status:"confirmed",
     timing:{kind:"instant",start:"2026-01-01T00:00:00Z",end:"2026-01-01T01:00:00Z"}}]];
 const rows=[];
 for(const [action,purpose,profile,row] of cases) for (const refusedRead of [true,false]) {
   const calls=[];
   let email="original@example.test";
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
     calls.push(request.workspace_action);
     if(request.workspace_action==="status")
       return {phase:"connected",generation:3,email,granted_purposes:[purpose]};
     if (refusedRead && email === "original@example.test") return {phase:"preview-unavailable"};
     return {profile,account_label:"replacement@example.test",usable_complete:true,rows:[row]};
   }}}},"google-workspace workspace-gmail-inbox workspace-calendar-read");
   const status=p.get("setup-workspace-status"), preview=p.get("setup-workspace-"+action);
   const feedback=p.get("setup-workspace-feedback");
   await status.listeners.click();
   await preview.listeners.click();
   const refused=feedback.textContent, disabled=preview.disabled;
   email="replacement@example.test";
   await status.listeners.click();
   await preview.listeners.click();
   rows.push({action,calls,refused,refusedRead,disabled,recovered:feedback.textContent});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(action=row['action']):
                self.assertTrue(row['disabled'])
                self.assertIn('Check Google Workspace connection', row['refused'])
                expected = 'preview is unavailable' if row['refusedRead'] else 'account or connection changed'
                self.assertIn(expected, row['refused'])
                self.assertNotIn('Replacement private', row['refused'])
                self.assertIn('Replacement private', row['recovered'])
                self.assertEqual(row['calls'], ['status', row['action'], 'status', row['action']])

    def test_workspace_preview_cannot_update_connection_status(self):
        result = self.run_script(r"""
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request.workspace_action);
   return {phase:"connected",generation:3,email:"reader@example.test",
     granted_purposes:request.workspace_action==="status" ? ["gmail-inbox"] : ["calendar-read"]};
 }}}},"google-workspace workspace-gmail-inbox workspace-calendar-read");
 const click=id=>p.get("setup-workspace-"+id).listeners.click();
 await click("status");
 await click("preview-inbox");
 const feedback=p.get("setup-workspace-feedback").textContent;
 const disabled=["preview-inbox","read-calendar"].every(id=>p.get("setup-workspace-"+id).disabled);
 await click("read-calendar");
 process.stdout.write(JSON.stringify({calls,disabled,feedback}));
""")
        self.assertEqual(result['calls'], ['status', 'preview-inbox'])
        self.assertTrue(result['disabled'])
        self.assertIn('Check Google Workspace connection', result['feedback'])

    def test_workspace_native_preview_error_requires_fresh_status(self):
        result = self.run_script(r"""
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request.workspace_action);
   if(request.workspace_action==="status") return calls.length===1
     ? {phase:"connected",generation:3,email:"reader@example.test",
        granted_purposes:["gmail-inbox","calendar-read"]}
     : {phase:"connected",generation:4,email:"reader@example.test",
        granted_purposes:["calendar-read"]};
   throw new Error("Google Workspace is unavailable");
 }}}},"google-workspace workspace-gmail-inbox workspace-calendar-read");
 const click=id=>p.get("setup-workspace-"+id).listeners.click();
 const inbox=p.get("setup-workspace-preview-inbox"), calendar=p.get("setup-workspace-read-calendar");
 await click("status");
 await click("preview-inbox");
 const retired=inbox.disabled && calendar.disabled;
 const recovery=p.get("setup-workspace-feedback").textContent;
 await click("read-calendar");
 await click("status");
 process.stdout.write(JSON.stringify({calls,retired,recovery,inboxDisabled:inbox.disabled,calendarEnabled:!calendar.disabled}));
""")
        self.assertEqual(result['calls'], ['status', 'preview-inbox', 'status'])
        self.assertTrue(result['retired'])
        self.assertIn('Check Google Workspace connection', result['recovery'])
        self.assertTrue(result['inboxDisabled'])
        self.assertTrue(result['calendarEnabled'])

    def test_workspace_calendar_preview_requires_click_and_renders_events(self):
        result = self.run_script(r"""
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request);
   if(request.workspace_action==="status") return {phase:"connected",generation:3,email:"reader@example.test",
     granted_purposes:["calendar-read"]};
   return {profile:"workspace-calendar-preview-v1",account_label:"reader@example.test",
     usable_complete:false,rows:[{title:"Synthetic appointment",status:"tentative",
       timing:{kind:"instant",start:"2026-01-01T12:00:00Z",end:"2026-01-01T13:00:00Z"}}]};
 }}}},"google-workspace workspace-gmail-inbox workspace-calendar-read");
 const before=calls.length;
 await p.get("setup-workspace-status").listeners.click();
 await p.get("setup-workspace-read-calendar").listeners.click();
 const rendered=p.get("setup-workspace-feedback").textContent;
 p.get("skip-account-setup").listeners.click();
 process.stdout.write(JSON.stringify({before,calls,rendered,after:p.get("setup-workspace-feedback").textContent}));
""")
        self.assertEqual(result['before'], 0)
        self.assertEqual(result['calls'], [{'workspace_action': 'status'},
                                          {'workspace_action': 'read-calendar', 'workspace_account': 'reader@example.test', 'workspace_generation': 3}])
        self.assertIn('Partial primary calendar preview', result['rendered'])
        self.assertIn('Synthetic appointment', result['rendered'])
        self.assertIn('Tentative', result['rendered'])
        self.assertEqual(result['after'], '')

    def test_workspace_calendar_preview_requires_bounded_event_projection(self):
        rows = self.run_script(r"""
 const rows=[], account="reader@example.test";
 for (const mode of ["instant","all-day","outer-extra","response-extra","unreviewed-window","timing-extra","reversed","invalid-day","wrong-midnight","invalid-instant","overflow-clock","unknown-offset","control-title","oversized-title"]){
   const requests=[];
   const base={title:"Synthetic appointment",status:"tentative",
     timing:{kind:"instant",start:"2030-03-10T12:00:00Z",end:"2030-03-10T13:00:00Z"}};
   if(["all-day","reversed","invalid-day","wrong-midnight"].includes(mode))base.timing={kind:"all-day",
     start:mode==="invalid-day"?"2030-02-30":"2030-03-10",end_exclusive:mode==="reversed"?"2030-03-09":"2030-03-11",
     zone:"America/Chicago",start_instant:"2030-03-10T06:00:00Z",end_instant:mode==="wrong-midnight"?"2030-03-11T07:00:00Z":"2030-03-11T05:00:00Z"};
   if(mode==="invalid-instant")base.timing.start="2030-02-30T12:00:00Z";
   if(mode==="overflow-clock")base.timing.start="2030-03-09T24:00:00Z";
   if(mode==="unknown-offset")base.timing.start="2030-03-10T12:00:00-00:00";
   if(mode==="outer-extra")base.description="Unapproved synthetic description";
   if(mode==="timing-extra")base.timing.source_field="Unapproved synthetic timing";
   if(mode==="control-title")base.title="Synthetic\n appointment";
   if(mode==="oversized-title")base.title="x".repeat(257);
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     requests.push(q);
     if(q.workspace_action==="status")return {phase:"connected",generation:3,email:account,
       requested_purposes:["calendar-read"],granted_purposes:["calendar-read"]};
     return {profile:"workspace-calendar-preview-v1",account_label:account,usable_complete:true,rows:[base],
       ...(mode==="response-extra"?{provider_payload:"Synthetic raw payload"}:{}),
       ...(mode==="unreviewed-window"?{start:"2030-03-10T06:00:00Z",end:"2030-03-11T06:00:00Z"}:{})};
   }}}},"google-workspace workspace-calendar-read");
   await p.get("setup-workspace-status").listeners.click();
   await p.get("setup-workspace-read-calendar").listeners.click();
   const setup=p.get("setup-workspace-feedback").textContent;
   await p.get("skip-account-setup").listeners.click();
   p.get("chat-text").value="Show my Google Calendar";
   await p.run("sendChat({preventDefault(){}})");
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const review=walk(chat).find(n=>n._text==="Review the next 24 hours"&&n.listeners.click);
   await review?.listeners.click();
   rows.push({mode,requests,setup,chat:chat.textContent});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 14)
        expected = [dict(workspace_action='status'), dict(workspace_action='read-calendar',
            workspace_account='reader@example.test', workspace_generation=3)]
        for row in rows:
            with self.subTest(mode=row['mode']):
                valid = row['mode'] in ('instant', 'all-day')
                self.assertEqual(row['requests'], expected * 2)
                for surface in ('setup', 'chat'):
                    self.assertEqual('Synthetic appointment' in row[surface], valid)
                if not valid:
                    self.assertIn('Could not confirm Google Workspace access', row['setup'])
                    self.assertIn('preview could not be confirmed', row['chat'])
                if row['mode'] == 'all-day':
                    self.assertIn('all day, end exclusive, America/Chicago', row['chat'])

    def test_connect_google_opens_setup_without_requesting_consent(self):
        result = self.run_script(r"""
 const calls=[];
 const bridge={messageHandlers:{canvasAssignment:{postMessage(request){calls.push(request);}}}};
 const configured=await boot(bridge,"gmail gmail-inbox google-calendar");
 await configured.get("skip-account-setup").listeners.click();
 configured.get("chat-text").value="Connect my Google Workspace";
 await configured.run("sendChat({preventDefault(){}})");
 const unconfigured=await boot(bridge,"canvas");
 unconfigured.get("chat-text").value="Link Google";
 await unconfigured.run("sendChat({preventDefault(){}})");
 process.stdout.write(JSON.stringify({
   calls, open:!configured.get("account-setup").hidden,
   google:!configured.get("setup-google-group").hidden,
   fallback:unconfigured.get("chat-transcript").textContent,
   model:configured.calls.map(call=>call.cmd),
 }));
""")
        self.assertTrue(result['open'])
        self.assertTrue(result['google'])
        self.assertEqual(result['calls'], [])
        self.assertEqual(result['model'], ['model-status'])
        self.assertIn('Google account setup is unavailable', result['fallback'])

    def test_declined_google_reader_return_preserves_explicit_scoped_retry(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const [field,flag,command,scope,label,profile] of [
   ["inbox_action","gmail-inbox","Preview Gmail label: School","School","Connect Gmail inbox","inbox-connection-status-v1"],
   ["calendar_action","google-calendar","Read Google Calendar on 2030-03-10","2030-03-10","Connect Google Calendar","calendar-connection-status-v1"]
 ])for(const stale of [false,true]){
   const calls=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     const phase=q[field]==="connect"?"awaiting-consent":
       q[field]==="status"?(calls.filter(r=>r[field]==="status").length===1?"consent-declined":"connected"):"disconnected";
     return {profile,phase,message:"Synthetic Google status"};
   }}}},flag);
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   const transcript=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const find=label=>walk(transcript).filter(n=>n._text===label&&n.listeners.click);
   await p.get("skip-account-setup").listeners.click();
   await say(command);
   await find(label)[0].listeners.click();
   await p.run("window.onFocus()");
   const retry=find(label)[1];
   const beforeRetry=calls.length;
   if(stale){
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
   }
   await retry?.listeners.click();
   await retry?.listeners.click();
   await p.run("window.onFocus()");
   const scopeButton=field==="inbox_action"?"Review Gmail label “"+scope+"”":"Review Calendar for "+scope;
   const read=find(scopeButton)[0];
   const before=calls.length;
   await read?.listeners.click();
   rows.push({field,stale,beforeRetry,calls:calls.map(q=>q[field]),before,read:Boolean(read),last:calls.at(-1)});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(field=row['field'], stale=row['stale']):
                field = row['field']
                read = 'read-label' if field == 'inbox_action' else 'read-day'
                if row['stale']:
                    self.assertEqual(row['calls'], [read, 'connect', 'status'])
                    self.assertFalse(row['read'])
                    continue
                self.assertEqual(row['calls'], [read, 'connect', 'status', 'connect', 'status', read])
                self.assertTrue(row['read'])
                self.assertEqual(row['beforeRetry'], 3)
                self.assertEqual(row['before'], 5)
                self.assertEqual(row['last'], {field: read, **(
                    {'requested_label': 'School'} if field == 'inbox_action' else {'day': '2030-03-10'}
                )})

    def test_workspace_reader_preview_in_chat_requires_exact_explicit_review(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const [purpose,action,command,button,label,caption] of [
   ["gmail-inbox","preview-inbox","Preview my Gmail inbox","Review Gmail inbox headers","Gmail","Current header"],
   ["calendar-read","read-calendar","Show my Google Calendar","Review the next 24 hours","Calendar","Current event"],
 ])
 for(const mode of ["current","foreign","stale","late","canceled","missing-grant"]) {
   const calls=[], entered=deferred(), held=deferred();
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(q.workspace_action==="status")return {phase:"connected",email:"reader@example.test",generation:9,
       requested_purposes:[purpose,"gmail-send"],
       granted_purposes:[mode==="missing-grant"?"gmail-send":purpose]};
     if(q.workspace_action===action){
       const boundary={account_label:mode==="foreign"?"other@example.test":"reader@example.test",usable_complete:true};
       const result=purpose==="gmail-inbox"?{...boundary,profile:"gmail-inbox-header-preview-v1",
         rows:[{internal_date:"2030-03-10T10:00:00Z",from_header:"Synthetic sender",subject_header:caption}]}
         :{...boundary,profile:"workspace-calendar-preview-v1",rows:[{title:caption,status:"tentative",
         timing:{kind:"all-day",start:"2030-03-10",end_exclusive:"2030-03-11",zone:"America/Chicago"}}]};
       if(mode==="late"){entered.resolve(result);return held.promise;}
       return mode==="canceled"?{phase:"preview-canceled"}:result;
     }
   }}}},"google-workspace workspace-gmail-send workspace-"+purpose);
   await p.get("skip-account-setup").listeners.click();
   p.get("chat-text").value=command;
   await p.run("sendChat({preventDefault(){}})");
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const read=walk(chat).find(n=>n._text===button && n.listeners.click);
   const before=calls.slice();
   if(mode==="stale"){
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
   }
   const pending=read?.listeners.click();
   if(mode==="late" && read){
     const result=await entered.promise;
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
     held.resolve(result);
   }
   await pending;
   await read?.listeners.click();
   rows.push({mode,action,before,calls,shown:chat.textContent.includes(caption),
     allDay:chat.textContent.includes("all day, end exclusive, America/Chicago") && chat.textContent.includes("Tentative"),
     offered:Boolean(read),canceled:chat.textContent.includes(label+" preview canceled")});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 12)
        for row in rows:
            with self.subTest(action=row["action"], mode=row["mode"]):
                mode = row["mode"]
                self.assertEqual(row["before"], [{"workspace_action": "status"}])
                self.assertEqual(row["offered"], mode != "missing-grant")
                reads = [call for call in row["calls"] if call["workspace_action"] != "status"]
                self.assertEqual(reads, [{"workspace_action": row["action"],
                                          "workspace_account": "reader@example.test",
                                          "workspace_generation": 9}] if mode in ("current", "foreign", "late", "canceled") else [])
                self.assertEqual(row["shown"], mode == "current")
                self.assertEqual(row["allDay"], mode == "current" and row["action"] == "read-calendar")
                self.assertEqual(row["canceled"], mode == "canceled")

    def test_standalone_calendar_view_refuses_malformed_projection(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const mode of ["exact","all-day","partial","bad-flags","bad-clock","raw-description","invalid-zone","out-of-window","reversed-window"]){
   const calls=[], begin="2030-03-10T12:00:00Z", end="2030-03-10T13:00:00Z";
   const event={event_id:"synthetic",title:"Synthetic event",status:"confirmed",blocks_time:true,
     timing:{kind:"instant",start:begin,end:"2030-03-10T12:05:00Z"}};
   if(mode==="all-day") event.timing={kind:"all-day",start:"2030-03-10",end_exclusive:"2030-03-11",
     zone:"America/Chicago",start_instant:"2030-03-10T06:00:00Z",end_instant:"2030-03-11T05:00:00Z"};
   if(mode==="bad-flags") delete event.blocks_time;
   if(mode==="bad-clock") event.timing.start="2030-02-30T12:00:00Z";
   if(mode==="raw-description") event.description="Unapproved synthetic description";
   if(mode==="out-of-window") event.timing={kind:"instant",start:"2030-03-10T13:00:00Z",end:"2030-03-10T13:05:00Z"};
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     return {profile:"calendar-primary-window-v1",calendar_zone:mode==="invalid-zone"?"Unknown/Zone":"UTC",
       usable_complete:mode!=="partial",start:begin,end:mode==="reversed-window"?begin:end,candidates:[event]};
   }}}},"google-calendar");
   await p.get("calendar-read").listeners.click();
   const setup=p.get("setup-calendar-feedback").textContent;
   await p.get("skip-account-setup").listeners.click();
   p.get("chat-text").value="Show my Google Calendar";
   await p.run("sendChat({preventDefault(){}})");
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   rows.push({mode,calls,setup,text:chat.textContent,
     suggestions:walk(chat).filter(n=>n._text==="Suggest a 30-minute window").length});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 9)
        for row in rows:
            with self.subTest(mode=row['mode']):
                self.assertEqual(row['calls'], [dict(calendar_action='read')] * 2)
                self.assertEqual('Synthetic event' in row['text'], row['mode'] in ('exact', 'all-day', 'partial'))
                self.assertEqual(row['suggestions'], 2 if row['mode'] in ('exact', 'all-day') else 0)
                if row['mode'] not in ('exact', 'all-day', 'partial'):
                    self.assertIn('Google Calendar request did not complete', row['setup'])
                    self.assertIn('Google Calendar request did not complete', row['text'])

    def test_calendar_suggestion_preserves_submillisecond_busy_boundaries(self):
        rows = self.run_script(r"""
 const rows=[];
 const start="2030-03-10T12:00:00Z", hour="2030-03-10T13:00:00Z";
 for(const [mode,busyEnd,end,wanted] of [
   ["exact","2030-03-10T12:05:00Z",hour,"2030-03-10T12:05:00Z"],
   ["fraction","2030-03-10T12:05:00.000001Z",hour,"2030-03-10T12:10:00Z"],
   ["short","2030-03-10T12:05:00.000001Z","2030-03-10T12:35:00Z",null],
 ]){
   const calls=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     return {profile:"calendar-primary-window-v1",calendar_zone:"UTC",usable_complete:true,start,end,
       candidates:[{title:"Synthetic busy time",status:"confirmed",blocks_time:true,timing:{kind:"instant",start,end:busyEnd}}]};
   }}}},"google-calendar");
   p.run('Date.now=()=>Date.parse("2030-03-10T11:55:00Z")');
   await p.get("skip-account-setup").listeners.click();
   p.get("chat-text").value="Show my Google Calendar";
   await p.run("sendChat({preventDefault(){}})");
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   walk(chat).find(n=>n._text==="Suggest a 30-minute window").listeners.click();
   const expected=wanted ? p.run("calendarTimeLabel("+JSON.stringify(wanted)+",'UTC')") + " to" :
     "No 30-minute window fits this snapshot.";
   const result=walk(chat).find(n=>n._text==="Calendar planning suggestion").parent.textContent;
   rows.push({mode,calls,matches:result.includes(expected)});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual([row['mode'] for row in rows], ['exact', 'fraction', 'short'])
        for row in rows:
            with self.subTest(mode=row['mode']):
                self.assertEqual(row['calls'], [dict(calendar_action='read')])
                self.assertTrue(row['matches'])

    def test_calendar_receipt_offers_only_exact_busy_intervals_inside_read_window(self):
        rows = self.run_script(r"""
 const rows=[];
 const minute="2030-03-10T12:05:00Z", end="2030-03-10T12:35:00Z";
 for(const [mode,start,blocks,status,receipt] of [
   ["exact",minute,true,"confirmed","a".repeat(32)],
   ["fraction","2030-03-10T12:05:00.000001Z",true,"confirmed","a".repeat(32)],
   ["tentative",minute,true,"tentative","a".repeat(32)],
   ["transparent",minute,false,"confirmed","a".repeat(32)],
   ["missing",minute,true,"confirmed",null],
 ]){
   const requests=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     requests.push(q);
     return {profile:"calendar-primary-window-v1",calendar_zone:"UTC",usable_complete:true,start,end,
       calendar_receipt:receipt,candidates:[{title:"Synthetic busy time",status,blocks_time:blocks,
         timing:{kind:"instant",start:minute,end}}]};
   }}}},"google-calendar");
   await p.get("skip-account-setup").listeners.click();
   p.get("chat-text").value="Show my Google Calendar";
   await p.run("sendChat({preventDefault(){}})");
   const windows=p.run("activeCalendarComparison.reviewedWindows()");
   rows.push({mode,requests,windows});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 5)
        for row in rows:
            with self.subTest(mode=row['mode']):
                self.assertEqual(row['requests'], [dict(calendar_action='read')])
                expected = [dict(start='2030-03-10T12:05:00Z',end='2030-03-10T12:35:00Z')] if row['mode'] == 'exact' else []
                self.assertEqual(row['windows'], expected)

    def test_workspace_pending_sign_in_keeps_read_intent_for_separate_review(self):
        rows = self.run_script(r"""
 const rows=[];
 El.prototype.isConnected=true;
 El.prototype.focus=function(){this.focused=true;};
 for(const mode of ["calendar","gmail","declined","setup","cleared","replaced"]){
   const calls=[],day="2030-03-10",purpose=mode==="gmail"?"gmail-inbox":"calendar-read";
   const account="fixture@example.test";
   let phase="awaiting-consent";
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(q.workspace_action!=="status")return {phase:"preview-canceled"};
     if(phase!=="connected")return {phase,requested_purposes:[purpose],granted_purposes:[]};
     return {phase,email:account,generation:8,requested_purposes:[purpose],granted_purposes:[purpose]};
   }}}},"google-workspace workspace-gmail-inbox workspace-calendar-read");
   await p.get("skip-account-setup").listeners.click();
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const button=(root,label)=>walk(root).findLast(n=>n._text===label&&n.listeners.click);
   await say(mode==="gmail"?"Find in my Gmail label “Seminar”: exam":
      "Compare my Google Calendar with my reviewed plan on "+day);
   const name=mode==="gmail"?"Gmail":"Calendar";
   const first=button(chat,"Recheck Workspace sign-in");
   p.get("chat-pending-reviews").open=true;p.run("renderPendingChatReviewPanel()");
   const list=p.get("chat-pending-review-list"),jump=button(list,"Go to Workspace "+name+" resume");
   const beforeJump=calls.slice();
   jump?.listeners.click();
   const afterJump=calls.slice();
   if(mode==="setup")await p.get("open-account-setup").listeners.click();
   if(mode==="cleared")await p.run("clearChat()");
   if(mode==="replaced")await say("Show my Google Calendar for 2030-03-11");
   if(mode==="declined")phase="consent-declined";
   else phase="exchanging";
   const prior=calls.length;
   await first?.listeners.click();
   const firstCheck=calls.slice(prior);
   let second=null,preview=null, beforeRead=[],afterRead=[];
   if(mode==="calendar"||mode==="gmail"){
     second=button(chat,"Recheck Workspace sign-in");
     phase="connected";
     await second?.listeners.click();
     const label=mode==="gmail"?"Review Gmail label selection":"Review Calendar for "+day;
     preview=button(chat,label);
     beforeRead=calls.slice();
     await preview?.listeners.click();
     afterRead=calls.slice();
   }
   rows.push({mode,first:!!first,focused:first?.focused===true,beforeJump,afterJump,firstCheck,
      second:!!second,preview:!!preview,beforeRead,afterRead,setup:!!button(chat,"Open Google Workspace setup"),
      plans:p.calls.filter(q=>q.cmd.startsWith("reviewed-"))});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        status = {"workspace_action":"status"}
        for row in rows:
            with self.subTest(mode=row["mode"]):
                mode = row["mode"]
                self.assertTrue(row["first"])
                self.assertTrue(row["focused"])
                self.assertEqual(row["beforeJump"], row["afterJump"])
                active = mode in ("calendar", "gmail", "declined")
                self.assertEqual(row["firstCheck"], [status] if active else [])
                self.assertEqual(row["setup"], mode == "declined")
                ready = mode in ("calendar", "gmail")
                self.assertEqual(row["second"], ready)
                self.assertEqual(row["preview"], ready)
                self.assertEqual(row["plans"], [])
                if ready:
                    self.assertEqual(row["beforeRead"], [status]*3)
                    exact = {"workspace_account":"fixture@example.test", "workspace_generation":8}
                    if mode == "calendar":
                        exact.update(workspace_action="read-calendar-day-for-plan", day="2030-03-10")
                    else:
                        exact.update(workspace_action="preview-inbox-label", requested_label="Seminar")
                    self.assertEqual(row["afterRead"], row["beforeRead"] + [exact])

    def test_workspace_preview_retries_a_temporary_status_failure_before_new_review(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const mode of ["initial","pending","malformed","cleared","replaced"]){
   const calls=[], day="2030-03-10";
   let phase=mode==="pending"?"pending":mode==="malformed"?"malformed":"unavailable";
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(q.workspace_action!=="status") return {phase:"preview-canceled"};
     if(phase==="error") throw Error("native bridge busy");
     if(phase==="malformed") return {phase:"connected",granted_purposes:["calendar-read"]};
     if(phase==="pending") return {phase:"exchanging"};
     if(phase==="unavailable") return {profile:"canvas-connection-message-v1",
       message:"Google Workspace request is unavailable."};
     return {phase:"connected",email:"reader@example.test",generation:12,
       requested_purposes:["calendar-read"],granted_purposes:["calendar-read"]};
   }}}},"google-workspace workspace-calendar-read");
   await p.get("skip-account-setup").listeners.click();
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const button=label=>walk(chat).findLast(n=>n._text===label&&n.listeners.click);
   await say("Compare my Google Calendar with my reviewed plan on "+day);
   if(mode==="pending"){
     phase="error";
     await button("Recheck Workspace sign-in")?.listeners.click();
   }
   const retry=button("Retry Workspace status");
   const initial=calls.slice();
   if(mode==="cleared")await p.run("clearChat()");
   if(mode==="replaced")await say("Show my Google Calendar for 2030-03-11");
   const before=calls.length;
   phase="ready";
   await retry?.listeners.click();
   const after=calls.slice(before);
   const review=button("Review Calendar for "+day);
   await review?.listeners.click();
   rows.push({mode,retry:!!retry,initial,after,review:!!review,read:calls.filter(q=>q.workspace_action&&q.workspace_action!=="status"),
     plans:p.calls.filter(q=>q.cmd.startsWith("reviewed-"))});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        status = {"workspace_action": "status"}
        for row in rows:
            with self.subTest(mode=row["mode"]):
                mode = row["mode"]
                recover = mode in ("initial", "pending")
                self.assertEqual(row["retry"], mode != "malformed")
                self.assertEqual(row["initial"], [status] * (2 if mode == "pending" else 1))
                self.assertEqual(row["after"], [status] if recover else [])
                self.assertEqual(row["review"], recover)
                self.assertEqual(row["read"], [{
                    "workspace_action": "read-calendar-day-for-plan", "day": "2030-03-10",
                    "workspace_account": "reader@example.test", "workspace_generation": 12,
                }] if recover else [])
                self.assertEqual(row["plans"], [])

    def test_workspace_status_replacement_moves_only_its_own_keyboard_focus(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const mode of ["pending","ready","denied","body","moved","setup","cleared","unfocused"]){
   const entered=deferred(), release=deferred(), calls=[], day="2030-03-10";
   let statusChecks=0;
   const p=await boot({messageHandlers:{canvasAssignment:{async postMessage(q){
     calls.push(q);
     if(q.workspace_action!=="status")return {phase:"preview-canceled"};
     if(++statusChecks===1)return {phase:"awaiting-consent"};
     if(statusChecks===2){entered.resolve();await release.promise;}
     if(mode==="pending")return {phase:"exchanging"};
     if(mode==="denied")return {phase:"consent-declined"};
     return {phase:"connected",email:"calendar@example.test",generation:15,
       requested_purposes:["calendar-read"],granted_purposes:["calendar-read"]};
   }}}},"google-workspace workspace-calendar-read");
   const doc=p.run("document");
   doc.body={};
   El.prototype.focus=function(){doc.activeElement=this;};
   await p.get("skip-account-setup").listeners.click();
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const button=label=>walk(chat).findLast(n=>n._text===label&&n.listeners.click&&!n.disabled);
   p.get("chat-text").value="Show my Google Calendar for "+day;
   await p.run("sendChat({preventDefault(){}})");
   const from=button("Recheck Workspace sign-in");
   if(mode!=="unfocused")from.focus();
   const checking=from.listeners.click();
   await entered.promise;
   if(mode==="body")doc.activeElement=doc.body;
   if(mode==="moved")p.get("chat-text").focus();
   if(mode==="setup")await p.get("open-account-setup").listeners.click();
   if(mode==="cleared")await p.run("clearChat()");
   release.resolve();
   await checking;
   const label=mode==="pending"?"Recheck Workspace sign-in":mode==="denied"?
     "Open Google Workspace setup":"Review Calendar for "+day;
   const target=button(label);
   rows.push({mode,offered:!!target,focused:!!target&&doc.activeElement===target,
     composer:doc.activeElement===p.get("chat-text"),calls});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(mode=row["mode"]):
                mode = row["mode"]
                self.assertEqual(row["offered"], mode not in ("setup", "cleared"))
                self.assertEqual(row["focused"], mode in ("pending", "ready", "denied", "body"))
                self.assertEqual(row["composer"], mode in ("moved", "unfocused"))
                self.assertTrue(all(q == {"workspace_action": "status"} or q == {"cancel": True}
                                    for q in row["calls"]))

    def test_workspace_replacement_preserves_escape_to_current_pending_review(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const mode of ["pending","calendar","gmail","rebuild"]){
   const calls=[],gmail=mode==="gmail",purpose=gmail?"gmail-inbox":"calendar-read";
   let first=true;
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(first){first=false;return {phase:"awaiting-consent"};}
     if(mode==="pending")return {phase:"exchanging"};
     return {phase:"connected",email:"fixture@example.test",generation:6,
       requested_purposes:[purpose],granted_purposes:[purpose]};
   }}}},"google-workspace "+(gmail?"workspace-gmail-inbox":"workspace-calendar-read"));
   const doc=p.run("document");
   El.prototype.isConnected=true;
   El.prototype.focus=function(){doc.activeElement=this;};
   await p.get("skip-account-setup").listeners.click();
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const button=(root,label)=>walk(root).findLast(n=>n._text===label&&n.listeners.click&&!n.disabled);
   p.get("chat-text").value=gmail?"Preview my Gmail inbox":"Show my Google Calendar";
   await p.run("sendChat({preventDefault(){}})");
   p.get("chat-pending-reviews").open=true;p.run("renderPendingChatReviewPanel()");
   const list=p.get("chat-pending-review-list"),source=gmail?"Gmail":"Calendar";
   const oldJump=button(list,"Go to Workspace "+source+" resume");
   const old=button(chat,"Recheck Workspace sign-in");
   oldJump.listeners.click();
   const initial=doc.activeElement===old;
   await old.listeners.click();
   const next=button(chat,mode==="pending"?"Recheck Workspace sign-in":
     gmail?"Review Gmail inbox headers":"Review the next 24 hours");
   if(mode==="rebuild")p.run('planningDraft={id:"synthetic"};renderPendingChatReviewPanel()');
   const nextJump=button(list,"Go to Workspace "+source+(mode==="pending"?" resume":" preview"));
   const replaced=doc.activeElement===next;
   let prevented=false;
   chat.listeners.keydown({key:"Escape",target:next,preventDefault(){prevented=true;}});
   const back=doc.activeElement===nextJump;
   rows.push({mode,initial,replaced,back,prevented,calls});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(mode=row["mode"]):
                self.assertTrue(row["initial"])
                self.assertTrue(row["replaced"])
                self.assertTrue(row["back"])
                self.assertTrue(row["prevented"])
                self.assertEqual(row["calls"], [{"workspace_action": "status"}] * 2)

    def test_workspace_pending_resume_focuses_access_check_without_running_it(self):
        rows = self.run_script(r"""
 const rows=[];
 El.prototype.isConnected=true;
 El.prototype.focus=function(){this.focused=true;};
 for(const source of ["calendar","gmail"]) for(const phase of ["ready","cleared","setup","replaced"]){
   const calls=[], calendar=source==="calendar", purpose=calendar?"calendar-read":"gmail-inbox";
   const day="2030-03-10", account="reader@example.test", generation=9;
   let connected=false;
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(q.workspace_action==="status")return connected?{phase:"connected",email:account,generation,
       requested_purposes:[purpose],granted_purposes:[purpose]}:{phase:"disconnected"};
     return {phase:"preview-canceled"};
   }}}},"google-workspace workspace-gmail-inbox workspace-calendar-read");
   await p.get("skip-account-setup").listeners.click();
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const button=(root,label)=>walk(root).find(n=>n._text===label&&n.listeners.click);
   await say(calendar?"Compare my Google Calendar with my reviewed plan on "+day:"Preview Gmail label: Seminar");
   await button(chat,"Open Google Workspace setup").listeners.click();
   connected=true;
   const panel=p.get("chat-pending-reviews"),list=p.get("chat-pending-review-list");
   panel.open=true;p.run("renderPendingChatReviewPanel()");
   await p.get("skip-account-setup").listeners.click();
   const name=calendar?"Calendar":"Gmail";
   const resume=button(chat,"Resume "+name+" preview"), jump=button(list,"Go to Workspace "+name+" resume");
   const sourcesVisible=list.textContent.includes(account)||list.textContent.includes(day)||list.textContent.includes("Seminar");
   if(phase==="setup")await p.get("open-account-setup").listeners.click();
   if(phase==="cleared")await p.run("clearChat()");
   if(phase==="replaced")await say(calendar?"Show my Google Calendar":"Preview my Gmail inbox");
   const before=calls.slice();
   jump?.listeners.click();
   const afterJump=calls.slice();
   await resume?.listeners.click();
   const afterResume=calls.slice();
   if(phase==="ready"){
     const preview=button(chat,calendar?"Review Calendar for "+day:"Review Gmail label selection");
     await preview?.listeners.click();
   }
   rows.push({source,phase,jump:!!jump,focused:resume?.focused===true,sourcesVisible,before,afterJump,
     afterResume,calls,staleListed:!!button(list,"Go to Workspace "+name+" resume"),
     planCalls:p.calls.filter(q=>q.cmd.startsWith("reviewed-"))});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(source=row["source"], phase=row["phase"]):
                ready = row["phase"] == "ready"
                self.assertTrue(row["jump"])
                self.assertEqual(row["focused"], ready)
                self.assertFalse(row["sourcesVisible"])
                self.assertEqual(row["before"], row["afterJump"])
                self.assertEqual(row["afterResume"], row["before"] + ([{"workspace_action": "status"}] if ready else []))
                self.assertFalse(row["staleListed"])
                self.assertEqual(row["planCalls"], [])
                expected = {"workspace_account": "reader@example.test", "workspace_generation": 9}
                if row["source"] == "calendar":
                    expected.update(workspace_action="read-calendar-day-for-plan", day="2030-03-10")
                else:
                    expected.update(workspace_action="preview-inbox-label", requested_label="Seminar")
                self.assertEqual(row["calls"], row["afterResume"] + ([expected] if ready else []))

    def test_standalone_rolling_calendar_plan_uses_separate_explicit_review(self):
        rows = self.run_script(r"""
 const rows=[];
 const start="2030-03-10T06:00:00Z",end="2030-03-11T06:00:00Z";
 for(const mode of ["compare","briefing","connected","cleared","setup","replaced","declined","wrong-window"]){
   const calls=[];
   let connected=mode==="connected";
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     const status={profile:"calendar-connection-status-v1",message:"Synthetic Calendar status"};
     if(q.calendar_action==="connect")return {...status,phase:"awaiting-consent"};
     if(q.calendar_action==="status"){connected=true;return {...status,phase:"connected"};}
     if(q.calendar_action!=="read")return null;
     if(!connected)return {...status,phase:"disconnected"};
     if(mode==="declined")return {profile:"canvas-connection-message-v1",message:"Review canceled"};
     return {profile:"calendar-primary-window-v1",account_label:"reader@example.test",usable_complete:true,
        start,end,calendar_zone:"America/Chicago",candidates:[],
        ...(mode==="wrong-window"?{requested_day:"2030-03-10",day_zone:"America/Chicago"}:{})};
   }}}},"google-calendar");
   p.get("account-setup").hidden=true;
   const localPlan=()=>({status:"answered",tool:"day.reviewed",authority:"read-only-tools",
     reply:"Synthetic local plan",history_scope:"explicit host plan; no model or history mutation",effects:[],
     data:{effects:[],planning_window:{start,end},proposal:{authority:"proposal-only",blocks:[]}}});
   p.handlers["reviewed-calendar-comparison"]=localPlan;
   p.handlers["reviewed-day-plan"]=localPlan;
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const button=label=>walk(chat).findLast(n=>n._text===label&&n.listeners.click);
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   await say(mode==="briefing"?"Show my daily briefing with Google Calendar":"Compare my Google Calendar with my reviewed plan");
   const first=button("Review the next 24 hours for this request"), before=calls.slice();
   if(mode==="replaced")await say("Show my daily briefing with Google Calendar");
   await first?.listeners.click();
   if(mode!=="connected" && mode!=="replaced"){
     await button("Connect Google Calendar")?.listeners.click();
     await p.run("window.onFocus()");
   }
   const choice=button("Review Calendar for the next 24 hours");
   const beforeReview=calls.slice(), plansBefore=p.calls.filter(q=>q.cmd.startsWith("reviewed-"));
   if(mode==="cleared")await p.run("clearChat()");
   if(mode==="setup")await p.get("open-account-setup").listeners.click();
   await choice?.listeners.click();
   await choice?.listeners.click();
   rows.push({mode,first:!!first,before,beforeReview,plansBefore,calls,
     plans:p.calls.filter(q=>q.cmd.startsWith("reviewed-"))});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        read = {"calendar_action": "read"}
        for row in rows:
            with self.subTest(mode=row["mode"]):
                mode = row["mode"]
                self.assertTrue(row["first"])
                self.assertEqual(row["before"], [])
                initial = [] if mode == "replaced" else [read] if mode == "connected" else [
                    read, {"calendar_action": "connect"}, {"calendar_action": "status"}]
                self.assertEqual(row["beforeReview"], initial)
                self.assertEqual(row["plansBefore"], [{"cmd": "reviewed-calendar-comparison"}] if mode == "connected" else [])
                extra = [{"cancel": True}] if mode == "cleared" else [] if mode in ("connected", "setup", "replaced") else [read]
                self.assertEqual(row["calls"], initial + extra)
                expected = "reviewed-day-plan" if mode == "briefing" else "reviewed-calendar-comparison"
                self.assertEqual(row["plans"], [{"cmd": expected}] if mode in ("connected", "compare", "briefing") else [])

    def test_standalone_dated_calendar_plan_resumes_only_after_explicit_preview(self):
        rows = self.run_script(r"""
 const rows=[];
 const day="2030-03-10",zone="America/Chicago",start="2030-03-10T06:00:00Z",end="2030-03-11T05:00:00Z";
 for(const mode of ["compare","briefing","direct","cleared","declined","wrong-day"]){
   const calls=[];
   let connected=mode==="direct";
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     const status={profile:"calendar-connection-status-v1",message:"Synthetic Calendar status"};
     if(q.calendar_action==="connect")return {...status,phase:"awaiting-consent"};
     if(q.calendar_action==="status"){connected=true;return {...status,phase:"connected"};}
     if(q.calendar_action!=="read-day")return null;
     if(!connected)return {...status,phase:"disconnected"};
     if(mode==="declined")return {profile:"canvas-connection-message-v1",message:"Review canceled"};
     return {profile:"calendar-primary-window-v1",account_label:"reader@example.test",usable_complete:true,
        start,end,calendar_zone:zone,day_zone:zone,requested_day:mode==="wrong-day"?"2030-03-11":day,candidates:[]};
   }}}},"google-calendar");
   p.get("account-setup").hidden=true;
   p.handlers["reviewed-plan-on-date"]=()=>({status:"answered",tool:"day.reviewed",authority:"read-only-tools",
     reply:"Synthetic local plan",history_scope:"explicit host plan; no model or history mutation",effects:[],
     data:{effects:[],planning_window:{start,end:"2030-03-11T06:00:00Z"},
      selected_day:{day,zone,day_start:start,start,end,today_remaining:false},
      proposal:{authority:"proposal-only",blocks:[]}}});
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const button=label=>walk(chat).find(n=>n._text===label&&n.listeners.click);
   p.get("chat-text").value=(mode==="briefing"?"Show my daily briefing with Google Calendar":
     "Compare my Google Calendar with my reviewed plan")+" on "+day;
   await p.run("sendChat({preventDefault(){}})");
   if(!connected){
     await button("Connect Google Calendar").listeners.click();
     await p.run("window.onFocus()");
   }
   const choice=button("Review Calendar for "+day);
   const before={calls:calls.slice(),plans:p.calls.filter(q=>q.cmd==="reviewed-plan-on-date")};
   if(mode==="cleared")await p.run("clearChat()");
   await choice?.listeners.click();
   await choice?.listeners.click();
   rows.push({mode,before,calls,plans:p.calls.filter(q=>q.cmd==="reviewed-plan-on-date"),text:chat.textContent});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        read = {"calendar_action": "read-day", "day": "2030-03-10"}
        plan = {"cmd": "reviewed-plan-on-date", "day": "2030-03-10", "zone": "America/Chicago"}
        for row in rows:
            with self.subTest(mode=row["mode"]):
                mode = row["mode"]
                initial = [read] if mode == "direct" else [read, {"calendar_action": "connect"}, {"calendar_action": "status"}]
                self.assertEqual(row["before"], {"calls": initial, "plans": [plan] if mode == "direct" else []})
                after = [] if mode == "direct" else [{"cancel": True}] if mode == "cleared" else [read]
                self.assertEqual(row["calls"], initial + after)
                self.assertEqual(row["plans"], [plan] if mode in ("compare", "briefing", "direct") else [])

    def test_workspace_calendar_plan_uses_reviewed_window_without_actions(self):
        rows = self.run_script(r"""
 const results=[];
 const day="2030-03-10", zone="America/Chicago", start="2030-03-10T06:00:00Z", end="2030-03-11T05:00:00Z";
 for(const mode of ["dated","briefing","rolling","rolling-briefing","wrong-bound","missing-flags","extra-row-field","extra-response-field","missing-window","canceled","late"]){
   const calls=[], entered=deferred(), resume=deferred();
   const rolling=mode.startsWith("rolling");
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(q.workspace_action==="status")return {phase:"connected",email:"reader@example.test",generation:9,
       requested_purposes:["calendar-read"],granted_purposes:["calendar-read"]};
     if(mode==="canceled")return {phase:"preview-canceled"};
     return {profile:"workspace-calendar-preview-v1",account_label:"reader@example.test",usable_complete:false,
       ...(mode==="missing-window"?{}:{start}),end:rolling?"2030-03-11T06:00:00Z":mode==="wrong-bound"?"2030-03-11T04:00:00Z":end,
       ...(mode==="extra-response-field"?{provider_payload:"Synthetic raw payload"}:{}),
       ...(!rolling?{requested_day:day,day_zone:zone}:{}),
       rows:[{title:"Synthetic busy event",status:"confirmed",...(mode==="missing-flags"?{}:{blocks_time:true}),
         ...(mode==="extra-row-field"?{description:"Provider-only description"}:{}),
         timing:{kind:"instant",start:"2030-03-10T16:00:00Z",end:"2030-03-10T17:00:00Z"}},
         {title:"Transparent event",status:"confirmed",blocks_time:false,
         timing:{kind:"instant",start:"2030-03-10T16:00:00Z",end:"2030-03-10T17:00:00Z"}}]};
   }}}},"google-workspace workspace-calendar-read");
   await p.get("skip-account-setup").listeners.click();
   const provide=async ()=>{
     if(mode==="late"){entered.resolve();await resume.promise;}
     return {status:"answered",tool:"day.reviewed",authority:"read-only-tools",reply:"Synthetic briefing",
       history_scope:"explicit host plan; no model or history mutation",effects:[],
       data:{effects:[],planning_window:{start,end:"2030-03-11T06:00:00Z"},selected_day:{day,zone,day_start:start,start,end,today_remaining:false},
         proposal:{authority:"proposal-only",blocks:[{kind:"work",title:"Synthetic work",
            start:"2030-03-10T16:30:00Z",end:"2030-03-10T17:30:00Z"}]}}};
   };
   p.handlers["reviewed-plan-on-date"]=provide;
   p.handlers["reviewed-calendar-comparison"]=provide;
   p.handlers["reviewed-day-plan"]=provide;
   const command=mode.includes("briefing")?"Show my daily briefing with Google Calendar":"Compare my Google Calendar with my reviewed plan";
   p.get("chat-text").value=command+(rolling?"":" on "+day);
   await p.run("sendChat({preventDefault(){}})");
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const control=walk(chat).find(n=>n._text===(rolling?"Review the next 24 hours":"Review Calendar for "+day) && n.listeners.click);
   const before={calls:calls.slice(),plans:p.calls.filter(q=>q.cmd.startsWith("reviewed-"))};
   const pending=control?.listeners.click();
   if(mode==="late" && control){
     await entered.promise;
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
     resume.resolve();
   }
   await pending;
   const comparison=walk(chat).find(n=>n._text==="Calendar and reviewed plan · possible overlaps");
   results.push({mode,before,calls,plans:p.calls.filter(q=>q.cmd.startsWith("reviewed-")),comparison:Boolean(comparison),
     overlap:comparison?.parent?.textContent?.includes("Synthetic busy event") ?? false,
     transparent:comparison?.parent?.textContent?.includes("Transparent event") ?? false,
     briefing:chat.textContent.includes(rolling?"Daily briefing with Google Calendar":"Briefing with Google Calendar · "+day),
     shown:chat.textContent.includes("Synthetic busy event"),
     option:chat.textContent.includes("Review option"), other:p.calls.filter(q=>!q.cmd.startsWith("reviewed-")).map(q=>q.cmd),
     busy:p.run("chatBusy")});
 }
 process.stdout.write(JSON.stringify(results));
""")
        self.assertEqual(len(rows), 11)
        for row in rows:
            mode = row["mode"]
            with self.subTest(mode=mode):
                self.assertEqual(row["before"], {"calls": [{"workspace_action": "status"}], "plans": []})
                reads = [call for call in row["calls"] if call["workspace_action"] != "status"]
                expected = {"workspace_account": "reader@example.test", "workspace_generation": 9,
                            "workspace_action": "read-calendar-for-plan" if mode.startswith("rolling") else "read-calendar-day-for-plan"}
                if not mode.startswith("rolling"):
                    expected["day"] = "2030-03-10"
                self.assertEqual(reads, [expected])
                if mode.startswith("rolling"):
                    plans = [{"cmd": "reviewed-day-plan" if mode.endswith("briefing") else "reviewed-calendar-comparison"}]
                else:
                    plans = [{"cmd": "reviewed-plan-on-date", "day": "2030-03-10", "zone": "America/Chicago"}]
                self.assertEqual(row["plans"], [] if mode in ("missing-flags", "extra-row-field", "extra-response-field", "missing-window", "canceled") else plans)
                self.assertEqual(row["comparison"], mode in ("dated", "rolling"))
                self.assertEqual(row["overlap"], row["comparison"])
                self.assertFalse(row["transparent"])
                self.assertEqual(row["briefing"], mode.endswith("briefing"))
                if mode in ("extra-row-field", "extra-response-field", "missing-window"):
                    self.assertFalse(row["shown"])
                self.assertFalse(row["option"])
                self.assertTrue(all(command == "model-status" for command in row["other"]))
                self.assertFalse(row["busy"])

    def test_dated_calendar_preview_can_open_a_separate_change_review(self):
        rows = self.run_script(r"""
 const out=[], day="2030-03-10", zone="America/Chicago";
 for(const mode of ["standalone","workspace","workspace-plan","rolling","stale","expired","canceled","wrong-zone","typed","transcript","setup"]){
   const workspace=mode.startsWith("workspace");
   const calls=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(q.workspace_action==="status")return {phase:"connected",email:"reader@example.test",generation:9,
       requested_purposes:["calendar-read"],granted_purposes:["calendar-read"]};
     if(q.calendar_action==="change-begin"){
       if(mode==="canceled")return {phase:"preview-canceled"};
       return {profile:"calendar-change-review-v1",status:"reviewed",count:1,requested_day:day,
         day_zone:mode==="wrong-zone"?"America/New_York":zone,account_label:"reader@example.test"};
     }
     if(q.workspace_action)return {profile:"workspace-calendar-preview-v1",account_label:"reader@example.test",
       usable_complete:true,requested_day:day,day_zone:zone,rows:[],
       ...(mode==="workspace-plan"?{start:"2030-03-10T06:00:00Z",end:"2030-03-11T05:00:00Z"}:{})};
     return {profile:"calendar-primary-window-v1",calendar_zone:zone,usable_complete:true,candidates:[],
       ...(mode==="rolling"?{}:{requested_day:day,day_zone:zone})};
   }}}},workspace?"google-workspace workspace-calendar-read":"google-calendar");
   if(mode!=="setup")await p.get("skip-account-setup").listeners.click();
   p.run("Date.now=()=>1899360000000");
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const button=label=>walk(chat).find(n=>n._text===label && n.listeners.click);
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   const changeRequest="Review Calendar changes on "+day+" in "+zone;
   if(mode==="transcript"){
     const id="00000000-0000-4000-8000-000000000027";
     p.get("asr-file").files=[{name:"synthetic.wav",size:100,arrayBuffer:async()=>new Uint8Array(100).buffer}];
     p.handlers["asr-prepare"]=()=>({status:"asr-prepared",id,epoch:7});
     p.handlers["audio-binary"]=()=>({status:"asr-transcript",id,epoch:7,text:changeRequest});
     p.run("chooseASR()");await p.run("confirmASR()");
     if(calls.length || p.get("chat-text").value!==changeRequest)throw Error("Transcript triggered an unreviewed Calendar request.");
     await p.run("sendChat({preventDefault(){}})");
   }else if(mode==="setup"){
     p.get("calendar-day").value=day;
     await p.get("calendar-read-day").listeners.click();
     await button("Start a Calendar change review")?.listeners.click();
     if(calls.some(q=>q.calendar_action==="change-begin"))throw Error("The preview action started inside setup.");
     await p.get("setup-calendar-plan").listeners.click();
   }else{
     await say(mode==="typed" ? changeRequest :
       mode==="workspace-plan" ? "Compare my Google Calendar with my reviewed plan on "+day :
       "Show my Google Calendar"+(mode==="rolling"?"":" on "+day));
   }
   if(workspace)await button("Review Calendar for "+day)?.listeners.click();
   const action=button("Start a Calendar change review"), before=calls.slice();
   if(mode==="stale")await p.get("open-account-setup").listeners.click();
   if(mode==="expired")p.run("Date.now=()=>1899360300001");
   await action?.listeners.click();
   out.push({mode,action:Boolean(action),before,calls,text:chat.textContent});
 }
 process.stdout.write(JSON.stringify(out));
""", synthetic_audio=True)
        self.assertEqual(len(rows), 11)
        for row in rows:
            mode = row["mode"]
            with self.subTest(mode=mode):
                self.assertEqual(row["action"], mode not in ("rolling", "typed", "transcript"))
                before = [call for call in row["before"] if call.get("calendar_action") == "change-begin"]
                self.assertEqual(len(before), int(mode in ("typed", "transcript")))
                expected = {"calendar_action": "change-begin", "day": "2030-03-10", "day_zone": "America/Chicago"}
                if mode.startswith("workspace"):
                    expected["calendar_change_workspace"] = True
                calls = [call for call in row["calls"] if call.get("calendar_action") == "change-begin"]
                self.assertEqual(calls, [] if mode in ("rolling", "stale", "expired") else [expected])
                self.assertEqual("Temporary baseline for 1" in row["text"],
                                 mode not in ("rolling", "stale", "expired", "wrong-zone", "canceled"))

    def test_calendar_change_card_controls_follow_the_latest_connector_review(self):
        rows = self.run_script(r"""
 const out=[], day="2030-03-10";
 for(const mode of ["compare","retain","pause","replaced","foreign","canceled","setup","expired"]){
   const calls=[];
   let cancel=false;
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     if(!q.calendar_action)return {phase:"disconnected",requested_purposes:["calendar-read"],granted_purposes:[]};
     calls.push(q);
     if(cancel){cancel=false;return {phase:"preview-canceled"};}
     const phase={"change-begin":"reviewed","change-refresh":"compared","change-retain":"retained",
       "change-pause":"paused","change-resume":"resumed"}[q.calendar_action];
     const details={reviewed:{count:2},compared:{added:0,removed:1,changed:0},retained:{expires:1900000000}};
     return {profile:"calendar-change-review-v1",status:phase,requested_day:q.day || day,
       day_zone:"America/Chicago",account_label:"reader@example.test",...details[phase]};
   }}}},"google-calendar google-workspace workspace-calendar-read");
   await p.get("skip-account-setup").listeners.click();
   p.run("Date.now=()=>1899360000000");
   const chat=p.get("chat-transcript"), walk=n=>[n,...n.children.flatMap(walk)];
   const find=label=>walk(chat).filter(n=>n._text===label && n.listeners.click).at(-1);
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   await say("Review Workspace Calendar changes on "+day);
   const prior=find("Read this window again and compare");
   if(mode==="replaced")await say("Review Workspace Calendar changes on 2030-03-11");
   if(mode==="foreign")await say("Review standalone Calendar changes on "+day);
   if(mode==="canceled"){cancel=true;await say("Review Workspace Calendar changes on 2030-03-11");}
   if(mode==="pause")await say("Pause Workspace Calendar change review");
   if(mode==="setup")await p.get("open-account-setup").listeners.click();
   if(mode==="expired")p.run("Date.now=()=>1899360300001");
   const button=mode==="retain"?find("Review saving this baseline"):
     mode==="pause"?find("Resume the temporary review"):prior;
   const before=calls.length;
   await button?.listeners.click();
   out.push({mode,button:Boolean(button),disabled:button?.disabled===true,fresh:calls.slice(before),text:chat.textContent,
     extra:p.calls.filter(q=>q.cmd!=="model-status").map(q=>q.cmd)});
 }
 process.stdout.write(JSON.stringify(out));
""")
        self.assertEqual(len(rows), 8)
        for row in rows:
            mode = row["mode"]
            with self.subTest(mode=mode):
                self.assertTrue(row["button"])
                if mode == "replaced":
                    self.assertTrue(row["disabled"])
                action = {"retain": "retain", "pause": "resume"}.get(mode, "refresh")
                expected = {"calendar_action": "change-" + action, "calendar_change_workspace": True}
                self.assertEqual(row["fresh"], [] if mode in ("replaced", "setup", "expired") else [expected])
                self.assertEqual(row["extra"], [])
                self.assertEqual("1 removed" in row["text"], mode in ("compare", "foreign", "canceled"))

    def test_calendar_change_commands_require_explicit_native_review(self):
        rows = self.run_script(r"""
 const output=[];
 for(const mode of ["exact","extra","late","wrong-day","workspace-only","workspace-inbox-only","both","explicit-workspace","explicit-unavailable","canceled","incomplete"]){
   const calls=[], entered=deferred(), release=deferred();
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage:async q=>{
     calls.push(q);
     if(mode==="late"){entered.resolve();await release.promise;}
     if(mode==="canceled")return {phase:"preview-canceled"};
     const action=q.calendar_action.replace("change-","");
     const status={begin:"reviewed",refresh:"compared",pause:"paused",resume:"resumed",clear:"cleared"}[action];
     return {profile:"calendar-change-review-v1",status:mode==="incomplete"?"incomplete":status,
       requested_day:mode==="wrong-day"?"2030-03-11":"2030-03-10",
       day_zone:"America/Chicago",account_label:"reader@example.test",
       ...(status==="reviewed"&&mode!=="incomplete"?{count:2}:{}),
       ...(status==="compared"?{added:1,removed:1,changed:0}:{}),
       ...(mode==="extra"?{events:[{title:"Unapproved provider text"}]}:{})};
   }}}},mode==="workspace-only"?"google-workspace workspace-calendar-read":
     mode==="workspace-inbox-only"?"google-workspace workspace-gmail-inbox":
     ["both","explicit-workspace"].includes(mode)?"google-calendar google-workspace workspace-calendar-read":"google-calendar");
   await p.get("skip-account-setup").listeners.click();
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   const named=mode.startsWith("explicit-")?"Workspace ":"";
   const pending=say("Review "+named+"Calendar changes on 2030-03-10");
   if(mode==="late"){await entered.promise;await p.get("open-account-setup").listeners.click();release.resolve();}
   await pending;
   if(["exact","workspace-only","both","explicit-workspace"].includes(mode))for(const action of ["compare","pause","resume","clear"])
     await say(action+" the "+named+"Calendar change review");
   output.push({mode,calls,local:p.calls.map(q=>q.cmd),
     busy:p.run("chatBusy"),text:p.get("chat-transcript").textContent});
 }
 process.stdout.write(JSON.stringify(output));
""")
        self.assertEqual(len(rows), 11)
        for row in rows:
            with self.subTest(mode=row["mode"]):
                mode = row["mode"]
                expected = [{"calendar_action":"change-begin", "day":"2030-03-10"}]
                exact = mode in ("exact", "workspace-only", "both", "explicit-workspace")
                if exact:
                    expected.extend({"calendar_action":"change-"+op} for op in ("refresh","pause","resume","clear"))
                if mode in ("workspace-only", "explicit-workspace"):
                    for call in expected:
                        call["calendar_change_workspace"] = True
                self.assertEqual(row["calls"], [] if mode in ("workspace-inbox-only", "explicit-unavailable") else expected)
                self.assertEqual(row["local"], ["model-status"])
                self.assertFalse(row["busy"])
                self.assertNotIn("Unapproved provider text", row["text"])
                self.assertEqual("Temporary baseline for 2" in row["text"], exact)
                self.assertEqual("1 added, 1 removed, 0 changed" in row["text"], exact)
                self.assertEqual("No changes were inferred" in row["text"], mode == "incomplete")
                self.assertEqual("review canceled" in row["text"], mode == "canceled")

    def test_calendar_retention_requires_separate_native_actions_and_exact_date(self):
        rows = self.run_script(r"""
 const out=[];
 for(const mode of ["exact","wrong-date","named-zone","wrong-zone","invalid-zone","extra","canceled","inactive"]){
   const calls=[], day="2030-03-10";
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(mode==="canceled")return {phase:"preview-canceled"};
     const action=q.calendar_action;
     return {profile:"calendar-change-review-v1",status:action==="change-retain"?"retained":
       action==="change-restore"?"restored":"deleted-retained",
       account_label:action==="change-delete-retained"?"This local profile":"reader@example.test",
       day_zone:mode==="wrong-zone"?"America/New_York":"America/Chicago",requested_day:mode==="wrong-date"?"2030-03-11":day,
       ...(action==="change-delete-retained"?{existed:true}:{expires:1900000000}),
       ...(mode==="extra"?{events:[{title:"Unapproved details"}]}:{})};
   }}}},mode==="inactive"?"google-workspace workspace-gmail-inbox":
       "google-calendar google-workspace workspace-calendar-read");
   await p.get("skip-account-setup").listeners.click();
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   if(!mode.endsWith("-zone") && mode!=="wrong-date")await say("Keep the Workspace Calendar change review");
   const zone=mode==="invalid-zone"?" in Mars/Olympus":mode.endsWith("-zone")?" in America/Chicago":"";
   await say("Resume retained Workspace Calendar review on "+day+zone);
   await say("Delete retained Workspace Calendar review on "+day+zone);
   out.push({mode,calls,local:p.calls.map(x=>x.cmd),text:p.get("chat-transcript").textContent});
 }
 process.stdout.write(JSON.stringify(out));
""")
        self.assertEqual(len(rows), 8)
        for row in rows:
            with self.subTest(mode=row["mode"]):
                mode = row["mode"]
                day = "2030-03-10"
                calls = [{"calendar_action":"change-"+action, "day":day, "calendar_change_workspace":True}
                         for action in ("restore","delete-retained")]
                if mode.endswith("-zone"):
                    for call in calls:
                        call["day_zone"] = "America/Chicago"
                if mode != "wrong-date" and not mode.endswith("-zone"):
                    calls.insert(0,{"calendar_action":"change-retain","calendar_change_workspace":True})
                self.assertEqual(row["calls"], [] if mode in ("inactive","invalid-zone") else calls)
                self.assertEqual(row["local"], ["model-status"])
                self.assertNotIn("Unapproved details",row["text"])
                self.assertEqual("fingerprints saved" in row["text"], mode == "exact")
                self.assertEqual("ready for another approved" in row["text"], mode in ("exact","named-zone"))
                self.assertEqual("removed from active local state" in row["text"], mode in ("exact","named-zone"))

    def test_saved_calendar_status_uses_only_scoped_native_metadata(self):
        rows = self.run_script(r"""
 const out=[];
 for(const mode of ["typed","setup","empty","extra","wrong-window","inactive","late"]){
   const calls=[], entered=deferred(), release=deferred();
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage:async q=>{
     if(!q.calendar_action)return {phase:"connected",generation:3,email:"reader@example.test",
       requested_purposes:["calendar-read"],granted_purposes:["calendar-read"]};
     calls.push(q);
     if(mode==="late"){entered.resolve();await release.promise;}
     if(mode==="empty")return {profile:"calendar-change-review-v1",status:"not-retained",account_label:"reader@example.test"};
     return {profile:"calendar-change-review-v1",status:"retained-status",account_label:"reader@example.test",
       start:"2030-03-10T06:00:00Z",end:mode==="wrong-window"?"2030-03-09T06:00:00Z":"2030-03-11T05:00:00Z",
       expires:1900000000,...(mode==="extra"?{occurrences:["private synthetic event"]}:{})};
   }}}},mode==="inactive"?"google-workspace workspace-gmail-inbox":
       "google-calendar google-workspace workspace-calendar-read");
   if(mode!=="setup")await p.get("skip-account-setup").listeners.click();
   const say=async()=>{p.get("chat-text").value="Show retained Workspace Calendar review";await p.run("sendChat({preventDefault(){}})");};
   const pending=mode==="setup"?p.get("workspace-calendar-retained-status").listeners.click():say();
   if(mode==="late"){await entered.promise;await p.get("open-account-setup").listeners.click();release.resolve();}
   await pending;
   out.push({mode,calls:calls.filter(q=>q.calendar_action),local:p.calls.map(x=>x.cmd),
     text:p.get("chat-transcript").textContent});
 }
 process.stdout.write(JSON.stringify(out));
""")
        self.assertEqual(len(rows), 7)
        for row in rows:
            with self.subTest(mode=row["mode"]):
                mode = row["mode"]
                self.assertEqual(row["calls"], [] if mode == "inactive" else
                    [{"calendar_action":"change-retained-status","calendar_change_workspace":True}])
                self.assertEqual(row["local"], ["model-status"])
                self.assertNotIn("private synthetic event", row["text"])
                self.assertEqual("Saved window" in row["text"], mode in ("typed","setup"))
                self.assertEqual("No saved baseline is available" in row["text"], mode == "empty")

    def test_calendar_busy_comparison_keeps_the_current_retry_control(self):
        result = self.run_script(r"""
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
   calls.push(q);
   if(q.calendar_action==="change-refresh" && calls.length===2) return {phase:"change-review-busy"};
   const compared=q.calendar_action==="change-refresh";
   return {profile:"calendar-change-review-v1",status:compared?"compared":"reviewed",
     account_label:"reader@example.test",requested_day:"2030-03-10",day_zone:"America/Chicago",
     ...(compared?{added:0,removed:0,changed:0}:{count:2})};
 }}}},"google-calendar");
 await p.get("skip-account-setup").listeners.click();
 p.run("Date.now=()=>1899360000000");
 p.get("chat-text").value="Review standalone Calendar changes on 2030-03-10";
 await p.run("sendChat({preventDefault(){}})");
 const transcript=p.get("chat-transcript"), walk=n=>[n,...n.children.flatMap(walk)];
 const compare=walk(transcript).find(node=>node._text==="Read this window again and compare");
 await compare.listeners.click();
 const retry=!compare.disabled;
 await compare.listeners.click();
 process.stdout.write(JSON.stringify({calls,retry,text:transcript.textContent}));
""")
        self.assertTrue(result['retry'])
        self.assertIn('Calendar comparison is busy.', result['text'])
        self.assertEqual(result['calls'], [{'calendar_action':'change-begin','day':'2030-03-10'},
                                         {'calendar_action':'change-refresh'},
                                         {'calendar_action':'change-refresh'}])

    def test_saved_calendar_resume_retires_after_expiry_or_replacement(self):
        rows = self.run_script(r"""
 const out=[];
 for (const mode of ["expired-status","expiry","new-status","delete","foreign","setup","clear"]) {
   const calls=[];
   const initial=1899360000000;
   const expires=initial/1000+(mode==="expired-status"?-1:5);
   const profile="calendar-change-review-v1", account_label="reader@example.test";
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if (q.calendar_action==="change-delete-saved")
       return {profile,status:"deleted-retained",account_label:"This local profile",existed:true};
     if (q.calendar_action==="change-retained-status")
       return {profile,status:"retained-status",account_label,start:"2030-03-10T06:00:00Z",end:"2030-03-11T05:00:00Z",expires};
     return {phase:"preview-canceled"};
   }}}},"google-calendar google-workspace workspace-calendar-read");
   await p.get("skip-account-setup").listeners.click();
   p.run("Date.now=()=>"+initial);
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   const transcript=p.get("chat-transcript"), walk=n=>[n,...n.children.flatMap(walk)];
   await say("Show saved Workspace Calendar review");
   const first=walk(transcript).find(n=>n._text==="Resume saved review");
   if (mode==="expiry") {
     p.run("Date.now=()=>"+(initial+5000));
     for (const fire of p.timers.splice(0)) fire();
   }
   if (mode==="new-status") await say("Show saved Workspace Calendar review");
   if (mode==="delete") await say("Delete saved Workspace Calendar review");
   if (mode==="foreign") await say("Show saved standalone Calendar review");
   if (mode==="setup") await p.get("open-account-setup").listeners.click();
   if (mode==="clear") await p.run("clearChat()");
   const before=calls.length, disabled=first?.disabled===true;
   await first?.listeners.click();
   out.push({mode,has:Boolean(first),disabled,restores:calls.slice(before),text:transcript.textContent});
 }
 process.stdout.write(JSON.stringify(out));
""")
        for row in rows:
            with self.subTest(mode=row['mode']):
                self.assertEqual(row['has'], row['mode'] != 'expired-status')
                self.assertEqual(row['disabled'], row['mode'] in ('expiry', 'new-status', 'delete', 'setup', 'clear'))
                self.assertEqual(row['restores'], [{'calendar_action':'change-restore-saved',
                    'calendar_change_workspace':True}] if row['mode'] == 'foreign' else [])
                self.assertEqual('Saved review expired' in row['text'], row['mode'] in ('expiry','expired-status'))

    def test_resume_saved_calendar_carries_no_page_supplied_window(self):
        rows = self.run_script(r"""
 const out=[];
 for(const mode of ["typed","card","stale-card","canceled","bad-window","extra"]){
   const calls=[];
   const start="2030-03-10T06:00:00Z", end="2030-03-11T05:00:00Z";
   const profile="calendar-change-review-v1", account_label="reader@example.test", expires=1900000000;
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     if(!q.calendar_action)return {phase:"connected",generation:3,email:account_label,
       requested_purposes:["calendar-read"],granted_purposes:["calendar-read"]};
     calls.push(q);
     if(q.calendar_action==="change-retained-status")
       return {profile,status:"retained-status",account_label,start,end,expires};
     if(mode==="canceled")return {phase:"preview-canceled"};
     return {profile,status:"restored",account_label,expires,
       window_start:start,window_end:mode==="bad-window"?start:end,
       ...(mode==="extra"?{occurrences:["synthetic private event"]}:{})};
   }}}},"google-calendar google-workspace workspace-calendar-read");
   await p.get("skip-account-setup").listeners.click();
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   const transcript=p.get("chat-transcript"), walk=n=>[n,...n.children.flatMap(walk)];
   if(mode.endsWith("card")){
     await say("Show saved Workspace Calendar review");
     const button=walk(transcript).find(n=>n._text==="Resume saved review");
     if(mode==="stale-card")await p.get("open-account-setup").listeners.click();
     await button.listeners.click();
   }else await say("Resume saved Workspace Calendar review");
   out.push({mode,calls,text:transcript.textContent,local:p.calls.map(q=>q.cmd)});
 }
 process.stdout.write(JSON.stringify(out));
""")
        self.assertEqual(len(rows), 6)
        for row in rows:
            with self.subTest(mode=row["mode"]):
                mode = row["mode"]
                actions = ["retained-status"] if mode.endswith("card") else []
                if mode != "stale-card":
                    actions.append("restore-saved")
                self.assertEqual(row["calls"], [
                    {"calendar_action": "change-" + action, "calendar_change_workspace": True}
                    for action in actions
                ])
                self.assertNotIn("synthetic private event", row["text"])
                self.assertEqual(row["local"], ["model-status"])
                self.assertEqual("ready for another approved" in row["text"], mode in ("typed", "card"))

    def test_delete_saved_calendar_requires_current_explicit_native_confirmation(self):
        rows = self.run_script(r"""
 const out=[];
 for(const mode of ["typed","setup","canceled","empty","extra","inactive"]){
   const calls=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     if(!q.calendar_action)return {phase:"disconnected",requested_purposes:["calendar-read"],granted_purposes:[]};
     calls.push(q);
     if(mode==="canceled")return {phase:"preview-canceled"};
     return {profile:"calendar-change-review-v1",status:"deleted-retained",account_label:"This local profile",
       existed:mode!=="empty",...(mode==="extra"?{occurrences:["private synthetic event"]}:{})};
   }}}},mode==="inactive"?"google-workspace workspace-gmail-inbox":
       "google-calendar google-workspace workspace-calendar-read");
   if(mode==="setup")await p.get("workspace-calendar-delete-saved").listeners.click();
   else {
     await p.get("skip-account-setup").listeners.click();
     p.get("chat-text").value="Delete saved Workspace Calendar review";
     await p.run("sendChat({preventDefault(){}})");
   }
   out.push({mode,calls,local:p.calls.map(x=>x.cmd),text:p.get("chat-transcript").textContent});
 }
 process.stdout.write(JSON.stringify(out));
""")
        self.assertEqual(len(rows),6)
        for row in rows:
            with self.subTest(mode=row["mode"]):
                mode = row["mode"]
                self.assertEqual(row["calls"], [] if mode=="inactive" else
                    [{"calendar_action":"change-delete-saved","calendar_change_workspace":True}])
                self.assertEqual(row["local"],["model-status"])
                self.assertNotIn("private synthetic event",row["text"])
                self.assertEqual("removed from active local state" in row["text"],mode in ("typed","setup"))
                self.assertEqual("There was no saved baseline" in row["text"],mode=="empty")

    def test_reviewed_gmail_and_calendar_briefing_does_not_start_a_new_source_read(self):
        results = self.run_script(r"""
 const rows=[];
 for(const mode of ["exact","button-calendar","button-gmail","stale-button","transcript","missing","expired","late-setup","late-expiry","retire","retire-gmail","timeout"]){
 const calls=[], account="reader@example.test";
 const entered=deferred(), resume=deferred();
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
   calls.push(q);
   if(q.inbox_action==="read")return {profile:"gmail-inbox-header-preview-v1",account_label:account,
     usable_complete:true,rows:[{internal_date:"2030-03-10T09:00:00Z",from_header:"Fixture sender",subject_header:"Fixture header"}]};
   if(q.workspace_action==="status")return {phase:"connected",email:account,generation:3,
     requested_purposes:["calendar-read"],granted_purposes:["calendar-read"]};
   if(q.workspace_action==="read-calendar-for-plan")return {profile:"workspace-calendar-preview-v1",
     account_label:account,usable_complete:true,start:"2030-03-10T06:00:00Z",end:"2030-03-11T06:00:00Z",
     rows:[{title:"Fixture event",status:"confirmed",blocks_time:true,
       timing:{kind:"instant",start:"2030-03-10T12:00:00Z",end:"2030-03-10T13:00:00Z"}}]};
   throw Error("Unexpected source operation");
 }}}},"gmail-inbox google-workspace workspace-calendar-read");
 p.handlers["reviewed-day-plan"]=async ()=>{
   if(mode.startsWith("late-")){entered.resolve();await resume.promise;}
   return {status:"answered",tool:"day.reviewed",authority:"read-only-tools",
   reply:"Fixture plan",history_scope:"explicit host plan; no model or history mutation",effects:[],
   data:{coverage:"no reviewed rows selected",effects:[]}};
 };
 p.handlers["reviewed-calendar-comparison"]=()=>({status:"answered",tool:"day.reviewed",authority:"read-only-tools",
   history_scope:"explicit host plan; no model or history mutation",effects:[],
   data:{coverage:"no reviewed rows selected",effects:[]}});
 await p.get("skip-account-setup").listeners.click();
 const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
 if(!["missing","button-gmail"].includes(mode))await say("Preview my Gmail inbox");
 await say("Compare my Google Calendar with my reviewed plan");
 const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
 const approval=walk(chat).find(n=>n._text==="Review the next 24 hours"&&n.listeners.click);
 await approval?.listeners.click();
 if(mode==="button-gmail")await say("Preview my Gmail inbox");
 const command="Show my daily briefing with reviewed Gmail and Calendar previews";
 let reviewedTranscript=false;
 if(mode==="transcript"){
   const id="00000000-0000-4000-8000-000000000027", previous=calls.length;
   p.get("asr-file").files=[{name:"synthetic.wav",size:100,arrayBuffer:async()=>new Uint8Array(100).buffer}];
   p.handlers["asr-prepare"]=()=>({status:"asr-prepared",id,epoch:7});
   p.handlers["audio-binary"]=()=>({status:"asr-transcript",id,epoch:7,text:command});
   p.run("chooseASR()");await p.run("confirmASR()");
   reviewedTranscript=p.get("chat-text").value===command && calls.length===previous &&
     !chat.textContent.includes("Daily briefing with reviewed Gmail and Calendar");
 }
 const before={native:calls.length,local:p.calls.length};
 if(mode==="expired")p.run("const previousTime=Date.now(); Date.now=()=>previousTime+300001;");
 const button=walk(chat).find(n=>n._text==="Show briefing with reviewed Gmail and Calendar"&&n.listeners.click);
 const buttonHost=button?.parent?.textContent||"";
 if(mode==="stale-button")await p.get("open-account-setup").listeners.click();
 const done=mode.startsWith("button")||mode==="stale-button"?button?.listeners.click():
   mode==="transcript"?p.run("sendChat({preventDefault(){}})"):say(command);
 if(mode.startsWith("late-")){
   await entered.promise;
   if(mode==="late-setup")await p.get("open-account-setup").listeners.click();
   else p.run("const delayedTime=Date.now(); Date.now=()=>delayedTime+300001;");
   resume.resolve();
 }
 await done;
 const getCombined=()=>walk(chat).find(n=>n._text==="Daily briefing with reviewed Gmail and Calendar");
 const body=getCombined()?.parent?.textContent||"";
 const native=calls.slice(before.native), local=p.calls.slice(before.local);
 if(mode==="retire")await p.get("open-account-setup").listeners.click();
 if(mode==="retire-gmail")await say("Preview my Gmail inbox");
 if(mode==="timeout")await p.timers.at(-1)();
 rows.push({mode,before,native,local,body,reviewedTranscript,buttonHost,oldControlDisabled:button?.disabled??false,visible:!!getCombined()});
 }
 process.stdout.write(JSON.stringify(rows));
""", synthetic_audio=True)
        self.assertEqual(len(results), 12)
        for result in results:
            with self.subTest(mode=result["mode"]):
                mode = result["mode"]
                self.assertEqual(result["before"]["native"], 2 if mode == "missing" else 3)
                self.assertFalse(any(row.get("workspace_action") != "status" for row in result["native"]))
                self.assertEqual(result["local"], [] if mode in ("missing", "expired", "stale-button") else [{"cmd":"reviewed-day-plan"}], result)
                self.assertEqual(result["visible"], mode in ("exact", "button-calendar", "button-gmail", "transcript"))
                self.assertEqual(result["reviewedTranscript"], mode == "transcript")
                if mode == "stale-button":
                    self.assertTrue(result["oldControlDisabled"])
                if mode.startswith("button"):
                    self.assertIn("Fixture event" if mode == "button-calendar" else "Fixture header", result["buttonHost"])
                if mode == "missing":
                    self.assertFalse(result["buttonHost"])
                if mode in ("exact", "button-calendar", "button-gmail", "transcript", "retire", "retire-gmail", "timeout"):
                    for value in ("no current reviewed items", "Fixture header", "Fixture event", "reader@example.test"):
                        self.assertIn(value, result["body"])
                else:
                    self.assertFalse(result["body"])


    def test_stale_workspace_plan_snapshot_prompts_for_current_review(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const [reason,briefing] of [["setup",false],["expired",false],["setup",true],["expired",true],["lost-grant",false]]){
   const calls=[];
   let generation=4, email="old@example.test", grant="calendar-read";
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(q.workspace_action==="status")return {phase:"connected",email,generation,
       requested_purposes:["calendar-read","gmail-inbox"],granted_purposes:[grant]};
     return {profile:"workspace-calendar-preview-v1",account_label:email,usable_complete:true,
       start:"2030-03-10T00:00:00Z",end:"2030-03-11T00:00:00Z",rows:[]};
   }}}},"google-workspace workspace-calendar-read workspace-gmail-inbox");
   const plan=()=>({status:"answered",tool:"day.reviewed",authority:"read-only-tools",reply:"Synthetic briefing",
     history_scope:"explicit host plan; no model or history mutation",effects:[],
     data:{coverage:"no reviewed rows selected",effects:[]}});
   p.handlers["reviewed-calendar-comparison"]=plan;
   p.handlers["reviewed-day-plan"]=plan;
   await p.get("skip-account-setup").listeners.click();
   const say=async()=>{
     p.get("chat-text").value=briefing?"Show my daily briefing with Google Calendar":"Compare my Google Calendar with my reviewed plan";
     await p.run("sendChat({preventDefault(){}})");
   };
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const reviews=()=>walk(chat).filter(n=>n._text==="Review the next 24 hours" && n.listeners.click);
   await say(); await reviews()[0].listeners.click();
   if(reason==="setup"){
     generation=5;email="new@example.test";
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
   }else p.run("const vancePreviousNow=Date.now(); Date.now=()=>vancePreviousNow+301000;");
   if(reason==="lost-grant")grant="gmail-inbox";
   const before=calls.length, planBefore=p.calls.filter(q=>q.cmd.startsWith("reviewed-")).length;
   await say();
   const status=calls.slice(before), planAfter=p.calls.filter(q=>q.cmd.startsWith("reviewed-")).length;
   if(reviews().length===2)await reviews().at(-1).listeners.click();
   rows.push({reason,briefing,offered:reviews().length,status,planBefore,planAfter,calls:calls.slice(before)});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 5)
        for row in rows:
            with self.subTest(reason=row["reason"], briefing=row["briefing"]):
                status = {"workspace_action": "status"}
                setup = row["reason"] == "setup"
                lost_grant = row["reason"] == "lost-grant"
                self.assertEqual(row["offered"], 1 if lost_grant else 2)
                self.assertEqual(row["status"], [status])
                self.assertEqual(row["planBefore"], 1)
                self.assertEqual(row["planAfter"], 1)
                self.assertEqual(row["calls"], [status] if lost_grant else [status, {"workspace_action": "read-calendar-for-plan",
                    "workspace_account": "new@example.test" if setup else "old@example.test",
                    "workspace_generation": 5 if setup else 4}])

    def test_workspace_gmail_label_preview_requires_current_explicit_selection(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const mode of ["exact","other","generic","named","foreign","fallback","canceled","stale","replaced","late","missing-grant"]){
   const calls=[], entered=deferred(), held=deferred();
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(q.workspace_action==="cancel-label-review")return null;
     if(q.workspace_action==="status")return {phase:"connected",email:"reader@example.test",generation:9,
       requested_purposes:["gmail-inbox","gmail-send"],granted_purposes:[mode==="missing-grant"?"gmail-send":"gmail-inbox"]};
     if(mode==="canceled")return {phase:"preview-canceled"};
     const result={profile:mode==="fallback"?"gmail-inbox-header-preview-v1":"gmail-label-header-preview-v1",
       account_label:mode==="foreign"?"other@example.test":"reader@example.test",
       usable_complete:true,label_name:mode==="other"?"Another label":"Coursework",
       rows:[{internal_date:"2030-03-10T10:00:00Z",from_header:"Synthetic sender",subject_header:"Exam review"}]};
     if(mode==="late"){entered.resolve();return held.promise.then(()=>result);}
     return result;
   }}}},"google-workspace workspace-gmail-inbox workspace-gmail-send");
   await p.get("skip-account-setup").listeners.click();
   const talk=async value=>{p.get("chat-text").value=value;await p.run("sendChat({preventDefault(){}})");};
   await talk(mode==="generic"?"Choose a Gmail label":mode==="named"?"Preview Gmail label: Coursework":
     "Find in my Gmail label “Coursework”: Exam");
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const review=walk(chat).find(n=>n._text==="Review Gmail label selection" && n.listeners.click);
   const before=calls.slice();
   if(mode==="stale"){
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
   }else if(mode==="replaced")await talk("Choose a Gmail label");
   const pending=review?.listeners.click();
   if(mode==="late" && review){
     await entered.promise;
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
     held.resolve();
   }
   await pending;
   await review?.listeners.click();
   rows.push({mode,before,calls,review:Boolean(review),show:chat.textContent.includes("Exam review"),
     filtered:chat.textContent.includes("Matching Gmail headers"),
     other:chat.textContent.includes("without applying this filter"),busy:p.run("chatBusy")});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 11)
        for row in rows:
            mode = row["mode"]
            with self.subTest(mode=mode):
                self.assertEqual(row["before"], [{"workspace_action": "status"}])
                self.assertEqual(row["review"], mode != "missing-grant")
                request = {"workspace_action": "preview-inbox-label", "workspace_account": "reader@example.test",
                           "workspace_generation": 9}
                if mode != "generic":
                    request["requested_label"] = "Coursework"
                self.assertEqual([q for q in row["calls"] if q["workspace_action"] not in ("status", "cancel-label-review")],
                                 [] if mode in ("stale", "replaced", "missing-grant") else [request])
                self.assertEqual([q for q in row["calls"] if q["workspace_action"] == "cancel-label-review"],
                                 [{"workspace_action": "cancel-label-review", "workspace_account": "reader@example.test",
                                   "workspace_generation": 9}] if mode == "late" else [])
                self.assertEqual(row["show"], mode in ("exact", "other", "generic", "named"))
                self.assertEqual(row["filtered"], mode == "exact")
                self.assertEqual(row["other"], mode == "other")
                self.assertFalse(row["busy"])

    def test_workspace_gmail_label_results_retire_with_review_lifecycle(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const mode of ["setup","expired","expired-choice","status-change","status-same","status-denied","access-change","access-same","access-denied","new-preview"]){
   const calls=[];
   let generation=9, granted=true;
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(q.workspace_action==="status")return {phase:"connected",email:"reader@example.test",generation,
       requested_purposes:["gmail-inbox","gmail-send"],granted_purposes:[granted?"gmail-inbox":"gmail-send"]};
     return {profile:"gmail-label-header-preview-v1",account_label:"reader@example.test",
       usable_complete:true,label_name:"Coursework",
       rows:[{internal_date:"2030-03-10T10:00:00Z",from_header:"Synthetic sender",subject_header:"Distinct label header"}]};
   }}}},"google-workspace workspace-gmail-inbox workspace-gmail-send");
   await p.get("skip-account-setup").listeners.click();
   const talk=async value=>{p.get("chat-text").value=value;await p.run("sendChat({preventDefault(){}})");};
   await talk("Find in my Gmail label “Coursework”: Distinct");
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const find=label=>walk(chat).find(n=>n._text===label && n.listeners.click);
   const review=find("Review Gmail label selection");
   if(mode!=="expired-choice")await review.listeners.click();
   const before=chat.textContent.includes("Distinct label header"), count=calls.length;
   const priorPlan=find("Show my reviewed plan");
   if(mode==="setup"){
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
   }else if(mode.startsWith("expired")){
     p.timers.at(-1)();
   }else if(mode.startsWith("status-")){
     if(mode==="status-change")generation=10;
     if(mode==="status-denied")granted=false;
     await talk("Check Gmail inbox status");
   }else if(mode.startsWith("access-")){
     if(mode==="access-change")generation=10;
     if(mode==="access-denied")granted=false;
     await talk("Show account access");
     await find("Check Gmail sending status").listeners.click();
   }else await talk("Preview my Gmail inbox");
   const shown=chat.textContent.includes("Distinct label header");
   const filtered=chat.textContent.includes("Matching Gmail headers");
   const stillOffered=Boolean(find("Review Gmail label selection"));
   await review.listeners.click();
   if(!mode.endsWith("-same"))await priorPlan?.listeners.click();
   rows.push({mode,before,shown,filtered,stillOffered,after:calls.slice(count),
     planned:p.calls.some(q=>q.cmd==="reviewed-day-plan")});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 10)
        for row in rows:
            with self.subTest(mode=row["mode"]):
                mode = row["mode"]
                self.assertEqual(row["before"], mode != "expired-choice")
                self.assertEqual(row["shown"], mode.endswith("-same"))
                self.assertEqual(row["filtered"], mode.endswith("-same"))
                self.assertEqual(row["stillOffered"], mode.endswith("-same"))
                self.assertEqual(row["after"], [{"workspace_action": "status"}]
                                 if mode.startswith(("status-", "access-")) or mode in ("setup", "new-preview") else [])
                self.assertFalse(row["planned"])

    def test_workspace_examples_are_editable_and_require_the_matching_capability(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const mode of ["both","inbox","calendar","sender","standalone","web"]){
   const calls=[];
   const accounts=mode==="sender"?"google-workspace workspace-gmail-send":
      "google-workspace"+(mode!=="calendar"?" workspace-gmail-inbox":"")+
      (mode!=="inbox"?" workspace-calendar-read":"")+(mode==="standalone"?" gmail-inbox google-calendar":"");
   const bridge={messageHandlers:{canvasAssignment:{postMessage(q){calls.push(q);}}}};
   const p=await boot(mode==="web"?null:bridge,accounts);
   if(mode!=="web") await p.get("skip-account-setup").listeners.click();
   const field=p.get("chat-text"), chat=p.get("chat-transcript"), walk=n=>[n,...n.children.flatMap(walk)];
   field.value="What can you do?";
   await p.run("sendChat({preventDefault(){}})");
   const examples=[];
   for(const [label,expected] of [["Insert Gmail label search example","Find in my Gmail label “Course work”: exam"],
     ["Insert Gmail inbox preview example","Preview my Gmail inbox"],
     ["Insert Calendar preview example","Show my Google Calendar tomorrow"]]){
     const control=walk(chat).find(n=>n._text===label && n.listeners.click);
     if(!control)continue;
     field.value="Keep this unfinished request";
     await control.listeners.click();
     if(field.value!=="Keep this unfinished request")throw Error("existing wording was replaced");
     field.value="";
     await control.listeners.click();
     if(field.value!==expected)throw Error("example did not match the supported route");
     examples.push(label);
   }
   rows.push({mode,examples,calls,localCalls:p.calls.map(q=>q.cmd)});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 6)
        for row in rows:
            mode = row["mode"]
            with self.subTest(mode=mode):
                expected = ["Insert Gmail label search example"] if mode in ("both", "inbox", "standalone") else []
                if mode in ("both", "inbox"):
                    expected.append("Insert Gmail inbox preview example")
                if mode in ("both", "calendar"):
                    expected.append("Insert Calendar preview example")
                self.assertEqual(row["examples"], expected)
                self.assertEqual(row["calls"], [])
                self.assertTrue(all(cmd == "model-status" for cmd in row["localCalls"]))

    def test_workspace_dated_calendar_preview_preserves_explicit_day(self):
        rows = self.run_script(r"""
 const rows=[], day="2030-03-10";
 for(const mode of ["current","wrong-day","missing-zone","invalid-day","standalone"]){
   const calls=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(q.workspace_action==="status")return {phase:"connected",email:"reader@example.test",generation:9,
       requested_purposes:["calendar-read"],granted_purposes:["calendar-read"]};
     if(q.workspace_action==="read-calendar-day")return {profile:"workspace-calendar-preview-v1",
       account_label:"reader@example.test",usable_complete:true,requested_day:mode==="wrong-day"?"2030-03-11":day,
       ...(mode==="missing-zone"?{}:{day_zone:"America/Chicago"}),
       rows:[{title:"Reviewed date event",timing:{kind:"instant",start:day+"T15:00:00Z",end:day+"T16:00:00Z"}}]};
     if(q.calendar_action)return {profile:"canvas-connection-message-v1",message:"Synthetic standalone response."};
   }}}},"google-workspace workspace-calendar-read"+(mode==="standalone"?" google-calendar":""));
   await p.get("skip-account-setup").listeners.click();
   p.run('Date.prototype.toLocaleString = () => "Renderer local time";');
   p.get("chat-text").value="Show my Google Calendar on "+(mode==="invalid-day"?"2030-02-30":day);
   await p.run("sendChat({preventDefault(){}})");
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const review=walk(chat).find(n=>n._text==="Review Calendar for "+day && n.listeners.click);
   const before=calls.slice();
   await review?.listeners.click();
   await review?.listeners.click();
   rows.push({mode,before,calls,shown:chat.textContent.includes("Reviewed date event"),
     scope:chat.textContent.includes("Primary calendar · "+day+" in America/Chicago"),
     exactZone:chat.textContent.includes(p.run('calendarTimeLabel("2030-03-10T15:00:00Z", "America/Chicago")')),
     localTime:chat.textContent.includes("Renderer local time")});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 5)
        day = "2030-03-10"
        for row in rows:
            mode = row["mode"]
            with self.subTest(mode=mode):
                if mode == "standalone":
                    self.assertEqual(row["calls"], [{"calendar_action": "read-day", "day": day}])
                elif mode == "invalid-day":
                    self.assertEqual(row["calls"], [])
                else:
                    self.assertEqual(row["before"], [{"workspace_action": "status"}])
                    self.assertEqual(row["calls"], row["before"] + [
                        {"workspace_action": "read-calendar-day", "workspace_account": "reader@example.test",
                         "workspace_generation": 9, "day": day}
                    ])
                self.assertEqual(row["shown"], mode == "current")
                self.assertEqual(row["scope"], mode == "current")
                self.assertEqual(row["exactZone"], mode == "current")
                self.assertFalse(row["localTime"])

    def test_typed_workspace_connection_commands_open_only_explicit_setup(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const [command,purpose,operation] of [
   ["Connect Gmail","gmail-send","connect"],
   ["Connect Gmail inbox","gmail-inbox","connect"],
   ["Connect Google Calendar","calendar-read","connect"],
   ["Disconnect Gmail","gmail-send","disconnect"],
   ["Disconnect Gmail inbox","gmail-inbox","disconnect"],
   ["Disconnect Google Calendar","calendar-read","disconnect"],
 ])
 for(const mode of ["current","stale","unconfigured","standalone"]) {
   const calls=[];
   const standalone=purpose==="gmail-send"?"gmail":purpose==="calendar-read"?"google-calendar":"gmail-inbox";
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(q.workspace_action==="status")return {phase:"disconnected"};
     return {profile:"canvas-connection-message-v1",message:"Synthetic standalone response."};
   }}}},"google-workspace "+(mode==="standalone"?standalone+" ":"")+
     (mode==="unconfigured"?"":"workspace-"+purpose));
   await p.get("skip-account-setup").listeners.click();
   const chat=p.get("chat-transcript"), walk=n=>[n,...n.children.flatMap(walk)];
   p.get("chat-text").value=command;
   await p.run("sendChat({preventDefault(){}})");
   const before=calls.slice(), closed=p.get("account-setup").hidden;
   const button=walk(chat).find(n=>n._text==="Open Google Workspace setup" && n.listeners.click);
   if(mode==="stale"){
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
     calls.length=0;
   }
   await button?.listeners.click();
   rows.push({mode,purpose,operation,before,closed,button:Boolean(button),
     after:calls,opened:!p.get("account-setup").hidden,text:chat.textContent});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 24)
        for row in rows:
            mode, purpose, operation = row["mode"], row["purpose"], row["operation"]
            with self.subTest(mode=mode, purpose=purpose, operation=operation):
                self.assertTrue(row["closed"])
                self.assertEqual(row["button"], mode in ("current", "stale"))
                self.assertEqual(row["opened"], mode == "current")
                if mode == "standalone":
                    field = {"gmail-send": "gmail_action", "gmail-inbox": "inbox_action",
                             "calendar-read": "calendar_action"}[purpose]
                    self.assertEqual(row["before"], [{field: operation}])
                else:
                    self.assertEqual(row["before"], [])
                    self.assertEqual(row["after"], [{"workspace_action": "status"}] if mode == "current" else [])
                if row["button"] and operation == "disconnect":
                    self.assertIn("other Workspace purposes", row["text"])

    def test_typed_workspace_reader_status_uses_exact_configured_purpose(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const [purpose,caption] of [["gmail-inbox","Gmail inbox"],["calendar-read","Google Calendar"],["gmail-send","Gmail sending"]])
 for(const mode of ["granted","partial","stale","unconfigured"]) {
   const calls=[], held=deferred();
   const other=purpose==="gmail-send"?"calendar-read":"gmail-send";
   const granted=mode==="partial"?[other]:[purpose];
   const packet={phase:"connected",email:"reader@example.test",generation:9,
     requested_purposes:[purpose,other],granted_purposes:granted};
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(mode==="stale" && calls.length===1)return held.promise;
     return packet;
   }}}},"google-workspace workspace-"+other+(mode==="unconfigured"?"":" workspace-"+purpose));
   await p.get("skip-account-setup").listeners.click();
   p.get("chat-text").value="Check "+caption+" status";
   const pending=p.run("sendChat({preventDefault(){}})");
   if(mode==="stale"){
     await flush();
     const setup=p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
     held.resolve(packet);
     await setup;
   }
   await pending;
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const setup=walk(chat).find(n=>n._text==="Open Google Workspace setup" && n.listeners.click);
   const before=calls.length;
   await setup?.listeners.click();
   rows.push({caption,mode,calls,before,text:chat.textContent,setup:Boolean(setup),busy:p.run("chatBusy")});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(purpose=row["caption"], mode=row["mode"]):
                mode, label = row["mode"], row["caption"]
                self.assertTrue(all(q == {"workspace_action": "status"} for q in row["calls"]))
                self.assertEqual(row["before"], 0 if mode == "unconfigured" else 2 if mode == "stale" else 1)
                self.assertEqual(len(row["calls"]), row["before"] + (mode == "partial"))
                self.assertEqual(row["setup"], mode == "partial")
                self.assertEqual(label + " access granted" in row["text"], mode == "granted")
                self.assertEqual(label + " access was not granted" in row["text"], mode == "partial")
                self.assertFalse(row["busy"])

    def test_pending_reader_consent_keeps_the_requested_read_until_browser_return(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const [field,flag,command,profile,caption] of [
   ["inbox_action","gmail-inbox","Preview Gmail label: School","inbox-connection-status-v1","Review Gmail label “School”"],
   ["calendar_action","google-calendar","Read Google Calendar on 2030-03-10","calendar-connection-status-v1","Review Calendar for 2030-03-10"]
 ])for(const mode of ["connected","declined","stale","manual","status-error","status-refused","status-card"]) {
   const calls=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(q[field]==="status" && calls.filter(r=>r[field]==="status").length===1){
       if(mode==="status-error")throw Error("Synthetic status failure");
       if(mode==="status-refused")return null;
     }
     const phase=q[field]==="status"?(mode==="declined"?"consent-declined":"connected"):"exchanging";
     return {profile,phase,message:"Synthetic Google status"};
   }}}},flag);
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   await p.get("skip-account-setup").listeners.click();
   p.get("chat-text").value=command;
   await p.run("sendChat({preventDefault(){}})");
   if(mode==="stale"){
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
   }
   if(mode==="status-error" || mode==="status-refused"){
     await p.run("window.onFocus()");
     await p.run("window.onFocus()");
     if(calls.length!==2)throw Error("Failed status was automatically retried");
   }
   if(["manual","status-error","status-refused"].includes(mode)){
     p.get("chat-text").value=field==="inbox_action"?"Check Gmail inbox status":"Check Google Calendar status";
     await p.run("sendChat({preventDefault(){}})");
   }
   if(mode==="status-card"){
     p.run("showAccountAccessInChat()");
     const label=field==="inbox_action"?"Check Gmail inbox status":"Check Google Calendar status";
     await walk(chat).find(n=>n._text===label && n.listeners.click).listeners.click();
   }
   await p.run("window.onFocus()");
   const before=calls.slice(), read=walk(chat).find(n=>n._text===caption && n.listeners.click);
   await read?.listeners.click();
   const retry=walk(chat).some(n=>n._text===(field==="inbox_action"?"Connect Gmail inbox":"Connect Google Calendar") && n.listeners.click);
   rows.push({field,mode,before,calls,offered:Boolean(read),retry});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 14)
        for row in rows:
            with self.subTest(field=row['field'], mode=row['mode']):
                field = row['field']
                request = ({field: 'read-label', 'requested_label': 'School'} if field == 'inbox_action'
                           else {field: 'read-day', 'day': '2030-03-10'})
                expected = [request] if row['mode'] == 'stale' else [request, {field: 'status'}]
                if row['mode'] in ('status-error', 'status-refused', 'status-card'):
                    expected.append({field: 'status'})
                self.assertEqual(row['before'], expected)
                self.assertEqual(row['offered'], row['mode'] in ('connected', 'manual', 'status-error', 'status-refused', 'status-card'))
                self.assertEqual(row['retry'], row['mode'] == 'declined')
                self.assertEqual(row['calls'], expected + ([request] if row['offered'] else []))

    def test_google_reader_signin_restores_the_original_unlabelled_read(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const [field,flag,command,connection,readLabel,profile] of [
   ["inbox_action","gmail-inbox","Preview my Gmail inbox","Connect Gmail inbox","Preview inbox headers","inbox-connection-status-v1"],
   ["inbox_action","gmail-inbox","Preview one Gmail label","Connect Gmail inbox","Choose a Gmail label","inbox-connection-status-v1"],
   ["calendar_action","google-calendar","Read Google Calendar","Connect Google Calendar","Review Calendar for the next 24 hours","calendar-connection-status-v1"]
 ])for(const mode of ["retry","already-connected","stale"]){
   const calls=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     const phase=q[field]==="connect"?(mode==="already-connected"?"connected":"awaiting-consent"):
       q[field]==="status"?(calls.filter(r=>r[field]==="status").length===1?"consent-declined":"connected"):"disconnected";
     return {profile,phase,message:"Synthetic Google status"};
   }}}},flag);
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   const transcript=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const find=label=>walk(transcript).filter(n=>n._text===label&&n.listeners.click);
   await p.get("skip-account-setup").listeners.click();
   await say(command);
   await find(connection)[0]?.listeners.click();
   await p.run("window.onFocus()");
   await find(connection)[1]?.listeners.click();
   await p.run("window.onFocus()");
   const before=calls.slice();
   const read=find(readLabel)[0];
   if(mode==="stale"){
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
   }
   await read?.listeners.click();
   await read?.listeners.click();
   rows.push({field,mode,before,calls,offered:Boolean(read),command});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(command=row['command'], mode=row['mode']):
                field = row['field']
                read = 'read-label' if row['command'] == 'Preview one Gmail label' else 'read'
                actions = (read, 'connect')
                if row['mode'] != 'already-connected':
                    actions += ('status', 'connect', 'status')
                expected = [{field: action} for action in actions]
                self.assertEqual(row['before'], expected)
                self.assertTrue(row['offered'])
                self.assertEqual(row['calls'], expected if row['mode'] == 'stale' else expected + [{field: read}])

    def test_standalone_reader_chat_offers_retry_after_browser_refusal(self):
        result = self.run_script(r"""
 const results=[];
 for(const [purpose,setup,label,helper,profile] of [
   ["inbox","gmail-inbox","Connect Gmail inbox","gmailInboxFromChat","inbox-connection-status-v1"],
   ["calendar","google-calendar","Connect Google Calendar","googleCalendarFromChat","calendar-connection-status-v1"]
 ]) {
   const calls=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
     calls.push(request[purpose+"_action"]);
     return {profile,phase:["browser-unavailable","awaiting-consent","connected"][calls.length-1],
       message:calls.length===1?"Could not open Google sign-in.":"Finish sign-in in your browser."};
   }}}},setup);
   const scope=purpose==="inbox"?"Course updates":"2030-03-10";
   const continuation=purpose==="inbox"?{label:scope}:scope;
   await p.run(helper+'("connect", null, null, () => true, '+JSON.stringify(continuation)+')');
   const walk=node=>[node,...node.children.flatMap(walk)];
   const transcript=p.get("chat-transcript");
   const retry=walk(transcript).find(node=>node.textContent===label && node.listeners.click);
   if(retry)await retry.listeners.click();
   await p.run("window.onFocus()");
   const expected=purpose==="inbox"?"Review Gmail label “"+scope+"”":"Review Calendar for "+scope;
   results.push({calls,offered:Boolean(retry),restored:walk(transcript).some(node=>node.textContent===expected)});
 }
 process.stdout.write(JSON.stringify(results));
""")
        self.assertEqual(result, [{'calls': ['connect', 'connect', 'status'], 'offered': True, 'restored': True}] * 2)

    def test_messages_setup_reopen_clears_delivery_status_from_previous_review(self):
        result = self.run_script(r"""
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request);
   if(calls.length===1) return {phase:"enabled",latest_reply:{submission:"accepted",delivery:"delivered"}};
   return {phase:"unavailable"};
 }}}},"messages-route");
 const status=p.get("setup-messages-status"), feedback=p.get("setup-messages-feedback");
 await status.listeners.click();
 const first=feedback.textContent;
 p.get("skip-account-setup").listeners.click();
 await p.get("open-account-setup").listeners.click();
 const reopened=feedback.textContent, callsBeforeCheck=calls.length;
 await status.listeners.click();
 process.stdout.write(JSON.stringify({first,reopened,callsBeforeCheck,latest:feedback.textContent}));
""")
        self.assertIn('Delivery was confirmed.', result['first'])
        self.assertEqual(result['reopened'], '')
        self.assertEqual(result['callsBeforeCheck'], 1)
        self.assertEqual(result['latest'], 'Messages status is unavailable.')

    def test_uncertain_messages_submission_guides_recovery_without_dispatch(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const delivery of ["unconfirmed","delivered","undelivered"]) {
   const calls=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
     calls.push(request);
     return {phase:"enabled",latest_reply:{submission:"outcome-unknown",delivery}};
   }}}},"messages-route");
   await p.get("setup-messages-status").listeners.click();
   rows.push({calls,delivery,status:p.get("setup-messages-feedback").textContent});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(delivery=row["delivery"]):
                self.assertEqual(row["calls"], [{"messages_route": "status"}])
                self.assertIn("Submission of the latest reply is uncertain.", row["status"])
                self.assertEqual("Check the Messages conversation before retrying." in row["status"],
                                 row["delivery"] == "unconfirmed")

    def test_messages_setup_never_claims_delivery_from_an_invalid_reply_receipt(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const [phase,latest_reply] of [["enabled",{delivery:"delivered"}],
   ["enabled",{submission:"refused",delivery:"delivered"}],
   ["unavailable",{submission:"accepted",delivery:"delivered"}]]) {
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(){return {phase,latest_reply};}}}},
     "messages-route");
   await p.get("setup-messages-status").listeners.click();
   rows.push(p.get("setup-messages-feedback").textContent);
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for text in rows:
            self.assertNotIn('Delivery was confirmed', text)
            self.assertNotIn('latest reply', text)

    def test_messages_permissions_are_configured_and_use_separate_native_actions(self):
        result = self.run_script(r"""
 const calls=[];
 let calendarSubmission="accepted";
 const bridge={messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request);
   if (calendarSubmission==="resume-refused") return {phase:"opted-out",can_resume:true,resume_refused:true};
   if (calendarSubmission==="invalid") return {phase:"enabled",can_resume:false,
      latest_calendar_reply:{submission:"refused",delivery:"delivered"}};
   if (calendarSubmission!=="accepted") return {phase:"enabled",can_resume:false,
      latest_calendar_reply:{submission:calendarSubmission,delivery:"unconfirmed"}};
   return request.messages_route!=="manage" ? {phase:"opted-out",can_resume:request.messages_route==="status"} :
     {phase:"enabled",can_resume:false,latest_reply:{submission:"accepted",delivery:"undelivered"},
      latest_calendar_reply:{submission:"accepted",delivery:"delivered"}};
 }}}};
 const hidden=(await boot(bridge,"canvas")).get("setup-messages-route").hidden;
 const configured=await boot(bridge,"messages-route");
 const shown=!configured.get("setup-messages-route").hidden;
 const before=calls.length;
 await configured.get("setup-messages-status").listeners.click();
 const paused=configured.get("setup-messages-feedback").textContent;
 await configured.get("setup-messages-pause").listeners.click();
 const needsGrant=configured.get("setup-messages-feedback").textContent;
 calendarSubmission="resume-refused";
 await configured.get("setup-messages-manage").listeners.click();
 const resumeRefused=configured.get("setup-messages-feedback").textContent;
 calendarSubmission="accepted";
 await configured.get("setup-messages-manage").listeners.click();
 const enabled=configured.get("setup-messages-feedback").textContent;
 calendarSubmission="refused";
 await configured.get("setup-messages-status").listeners.click();
 const refused=configured.get("setup-messages-feedback").textContent;
 calendarSubmission="outcome-unknown";
 await configured.get("setup-messages-status").listeners.click();
 const uncertain=configured.get("setup-messages-feedback").textContent;
 calendarSubmission="invalid";
 await configured.get("setup-messages-status").listeners.click();
 const invalid=configured.get("setup-messages-feedback").textContent;
 process.stdout.write(JSON.stringify({hidden,shown,before,calls,paused,needsGrant,resumeRefused,enabled,refused,uncertain,invalid}));
""")
        self.assertTrue(result['hidden'])
        self.assertTrue(result['shown'])
        self.assertEqual(result['before'], 0)
        self.assertEqual(result['calls'], [
            {'messages_route': 'status'}, {'messages_route': 'pause'}, {'messages_route': 'manage'}, {'messages_route': 'manage'},
            {'messages_route': 'status'}, {'messages_route': 'status'}, {'messages_route': 'status'},
        ])
        self.assertIn('Choose Review resumption to review the new local grant', result['paused'])
        self.assertIn('A new local grant for this conversation is required', result['needsGrant'])
        self.assertIn('Resumption was refused. Replies are paused.', result['resumeRefused'])
        self.assertIn('Local reply permission is enabled', result['enabled'])
        self.assertIn('This status does not verify a live iMessage connection', result['enabled'])
        self.assertIn('transport accepted the latest reply', result['enabled'])
        self.assertIn('delivery failed', result['enabled'])
        self.assertIn('latest Calendar reply was delivered', result['enabled'])
        self.assertIn('latest Calendar reply was not submitted', result['refused'])
        self.assertIn('request a new Calendar review in Apple Messages', result['refused'])
        self.assertIn('Check the Messages conversation before retrying', result['uncertain'])
        self.assertNotIn('request a new Calendar review', result['uncertain'])
        self.assertNotIn('latest Calendar reply', result['invalid'])

    def test_canvas_status_from_chat_discards_an_old_setup_result(self):
        row = self.run_script(r"""
 const held=deferred(), calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
   calls.push(q);
   return calls.length===1 ? held.promise : {profile:"canvas-connection-message-v1",message:"Current Canvas connection"};
 }}}},"canvas");
 await p.get("skip-account-setup").listeners.click();
 const status=()=>{
   p.get("chat-text").value="Check Canvas status";
   return p.run("sendChat({preventDefault(){}})");
 };
 const pending=status();
 await flush();
 await p.get("open-account-setup").listeners.click();
 await p.get("skip-account-setup").listeners.click();
 held.resolve({profile:"canvas-connection-message-v1",message:"Old Canvas connection"});
 await pending;
 await status();
 process.stdout.write(JSON.stringify({calls,text:p.get("chat-transcript").textContent}));
""")
        self.assertNotIn("Old Canvas connection", row["text"])
        self.assertIn("Current Canvas connection", row["text"])
        self.assertEqual(row["calls"], [{"canvas_action": "status"}] * 2)

    def test_pending_professor_review_preserves_draft_and_recovery_authority(self):
        rows = self.run_script(r"""
 const rows=[];
 El.prototype.isConnected=true;
 El.prototype.focus=function(){this.focused=true;};
 for(const mode of ["draft","setup","cleared","canceled","outcome","reuse"]){
   const calls=[],origin="https://school.example.test";
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(q.course_clue)return {profile:"canvas-discover-courses-v1",course_clue:"ACCT",origin,
       matches:[{course_id:"82",code:"ACCT",name:"Accounting"}],coverage_complete:false};
     if(q.syllabus_course_id)return {profile:"canvas-discover-syllabus-v1",origin,
       course_id:"82",contacts:[],resource_sha256:"e".repeat(64),draft_ticket:"c".repeat(32),
       teachers:[{name:"Instructor",address:"teacher@example.test",section_id:"3"}],student_sections:["3"]};
     if(q.message_body)return {profile:"canvas-gmail-send-result-v1",status:mode==="outcome"?"outcome-unknown":"review-cleared"};
   }}}},"canvas gmail");
   await p.get("skip-account-setup").listeners.click();
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   const chat=p.get("chat-transcript"),panel=p.get("chat-pending-reviews"),list=p.get("chat-pending-review-list");
   const walk=n=>[n,...n.children.flatMap(walk)];
   const button=(root,label)=>walk(root).findLast(n=>n._text===label&&n.listeners.click);
   await say("Email my ACCT professor with subject “Secret synthetic subject” and message “Secret synthetic wording”");
   await button(chat,"ACCT · Accounting").listeners.click();
   panel.open=true;p.run("renderPendingChatReviewPanel()");
   await button(chat,"Draft to Instructor <teacher@example.test> · Section 3").listeners.click();
   const draft=button(chat,"Review local draft"), jump=button(list,"Go to professor draft review");
   const before=calls.slice();
   if(mode==="cleared")await p.run("clearChat()");
   if(mode==="setup")await p.get("open-account-setup").listeners.click();
   jump?.listeners.click();
   const afterDraftJump=calls.slice();
   if(["canceled","outcome","reuse"].includes(mode))await draft.listeners.click();
   const label=mode==="outcome"?"Go to professor outcome check":"Go to professor wording recovery";
   const target=button(chat,mode==="outcome"?"Recheck saved Gmail outcome":"Reuse wording in a new local draft");
   const recovery=button(list,label),beforeRecovery=calls.slice();
   recovery?.listeners.click();
   const afterRecovery=calls.slice();
   const leaks=list.textContent.includes("Secret synthetic")||list.textContent.includes("teacher@example.test");
   if(mode==="reuse")await target?.listeners.click();
   rows.push({mode,jump:!!jump,draftFocused:draft.focused===true,before,afterDraftJump,
      recovery:!!recovery,recoveryFocused:target?.focused===true,beforeRecovery,afterRecovery,calls,
      leaks,draftListed:!!button(list,"Go to professor draft review"),recoveryListed:!!button(list,label),
      prompt:p.run("pendingProfessorCourse")?.draftOnly??null});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(mode=row["mode"]):
                mode = row["mode"]
                recovering = mode in ("canceled", "outcome", "reuse")
                self.assertTrue(row["jump"])
                self.assertEqual(row["draftFocused"], mode not in ("setup", "cleared"))
                self.assertEqual(row["afterDraftJump"], row["before"] + ([{"cancel": True}] if mode == "cleared" else []))
                self.assertEqual(row["recovery"], recovering)
                self.assertEqual(row["recoveryFocused"], recovering)
                self.assertEqual(row["beforeRecovery"], row["afterRecovery"])
                self.assertEqual(row["calls"], row["afterRecovery"])
                self.assertFalse(row["leaks"])
                self.assertEqual(row["draftListed"], mode == "draft")
                self.assertEqual(row["recoveryListed"], mode in ("canceled", "outcome"))
                self.assertIs(row["prompt"], True if mode == "reuse" else None)

    def test_professor_canceled_gmail_review_can_prepare_fresh_exact_approval(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const mode of ["review-cleared","outcome-unknown","current-prompt","expired-prompt"]){
   const outcome=mode==="outcome-unknown"?mode:"review-cleared";
   const origin="https://school.example.test", calls=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
     calls.push(request);
     if(request.course_clue)return {profile:"canvas-discover-courses-v1",course_clue:"ACCT",origin,
       matches:[{course_id:"82",code:"ACCT",name:"Accounting"}],coverage_complete:false};
     if(request.syllabus_course_id)return {profile:"canvas-discover-syllabus-v1",origin,
       course_id:"82",contacts:[],resource_sha256:"e".repeat(64),draft_ticket:"c".repeat(32),
       teachers:[{name:"Instructor",address:"teacher@example.test",section_id:"3"}],student_sections:["3"]};
     if(request.message_body)return {profile:"canvas-gmail-send-result-v1",status:outcome};
   }}}},"canvas gmail");
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const button=label=>walk(chat).find(node=>node._text===label && node.listeners.click);
   await say("Email my ACCT professor with subject “Office hours” and message “Can we meet?”");
   await button("ACCT · Accounting").listeners.click();
   await button("Draft to Instructor <teacher@example.test> · Section 3").listeners.click();
   await say("Review my professor draft");
   const prepare=button("Prepare this wording for Gmail review");
   if(mode.endsWith("-prompt"))await say("Who is my instructor?");
   if(mode==="expired-prompt"){
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
   }
   const before=calls.length;
   await prepare?.listeners.click();
   rows.push({mode,prepare:Boolean(prepare),sameCalls:calls.length===before,
     reviewAgain:p.run("pendingProfessorCourse?.draftOnly===false"),
     statusCheck:Boolean(button("Recheck saved Gmail outcome"))});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(rows, [
            {"mode": "review-cleared", "prepare": True, "sameCalls": True,
             "reviewAgain": True, "statusCheck": False},
            {"mode": "outcome-unknown", "prepare": False, "sameCalls": True,
             "reviewAgain": False, "statusCheck": True},
            {"mode": "current-prompt", "prepare": True, "sameCalls": True,
             "reviewAgain": False, "statusCheck": False},
            {"mode": "expired-prompt", "prepare": True, "sameCalls": True,
             "reviewAgain": True, "statusCheck": False},
        ])

    def test_professor_workspace_send_refusal_offers_setup_without_resending(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const mode of ["workspace-send-unavailable","outcome-unknown","stale"]){
   const origin="https://school.example.test", calls=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(q.workspace_action==="status")return {phase:"disconnected"};
     if(q.course_clue)return {profile:"canvas-discover-courses-v1",course_clue:"ACCT",origin,
       matches:[{course_id:"82",code:"ACCT",name:"Accounting"}],coverage_complete:false};
     if(q.syllabus_course_id)return {profile:"canvas-discover-syllabus-v1",origin,
       course_id:"82",contacts:[],resource_sha256:"e".repeat(64),draft_ticket:"c".repeat(32),
       teachers:[{name:"Instructor",address:"teacher@example.test",section_id:"3"}],student_sections:["3"]};
     if(q.message_body)return {profile:"canvas-gmail-send-result-v1",
       status:mode==="stale"?"workspace-send-unavailable":mode};
   }}}},"canvas google-workspace workspace-gmail-send");
   await p.get("skip-account-setup").listeners.click();
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   const walk=n=>[n,...n.children.flatMap(walk)], chat=p.get("chat-transcript");
   const button=label=>walk(chat).find(node=>node._text===label && node.listeners.click);
   await say("Email my ACCT professor with subject “Office hours” and message “Can we meet?”");
   await button("ACCT · Accounting").listeners.click();
   await button("Draft to Instructor <teacher@example.test> · Section 3").listeners.click();
   await say("Review my professor draft");
   const setup=button("Open Google Workspace setup");
   if(mode==="stale"){
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
   }
   const before=calls.length;
   await setup?.listeners.click();
   rows.push({mode,setup:Boolean(setup),opened:!p.get("account-setup").hidden,
     wording:Boolean(button("Reuse wording in a new local draft")),outcome:Boolean(button("Recheck saved Gmail outcome")),
     priorReview:calls.filter(q=>q.message_body),after:calls.slice(before)});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 3)
        for row in rows:
            mode = row["mode"]
            with self.subTest(mode=mode):
                self.assertEqual(row["setup"], mode != "outcome-unknown")
                self.assertEqual(row["opened"], mode == "workspace-send-unavailable")
                self.assertEqual(row["wording"], mode != "outcome-unknown")
                self.assertEqual(row["outcome"], mode == "outcome-unknown")
                self.assertEqual(row["priorReview"], [
                    {"draft_ticket": "c" * 32, "teacher_index": 0,
                     "message_subject": "Office hours", "message_body": "Can we meet?"}
                ])
                self.assertEqual(row["after"], [{"workspace_action": "status"}] if row["opened"] else [])

    def test_canvas_status_after_unknown_gmail_outcome_keeps_wording_and_uncertainty(self):
        rows = self.run_script(r"""
 const rows=[];
 for (const mode of ["drift","unavailable","error"]) {
 const origin="https://school.example.test", calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request);
   if(request.course_clue)return {profile:"canvas-discover-courses-v1",course_clue:"ACCT",origin,
     matches:[{course_id:"82",code:"ACCT",name:"Accounting"}],coverage_complete:false};
   if(request.syllabus_course_id)return {profile:"canvas-discover-syllabus-v1",origin,
     course_id:"82",contacts:[],resource_sha256:"e".repeat(64),draft_ticket:"c".repeat(32),
     teachers:[{name:"Instructor",address:"teacher@example.test",section_id:"3"}],student_sections:["3"]};
   if(request.canvas_action==="status") {
     if(mode==="error") throw Error("synthetic Canvas error");
     return mode==="drift" ? {profile:"canvas-draft-status-v1",
       message:"Canvas account changed.",draft_current:false} : {};
   }
 }}}},"canvas");
 const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
 const chat=p.get("chat-transcript"),walk=node=>[node,...node.children.flatMap(walk)];
 const click=label=>walk(chat).find(node=>node.textContent===label && node.listeners.click).listeners.click();
 await p.run('offerProfessorDraftRecovery(addEntry("chat-assistant","Recovery","",""),chatTicket,'+
   '"Office hours","Could we meet?",{outcomeOnly:true,outcomeRecipient:"teacher@example.test"})');
 await say("Recheck saved Gmail outcome");
 await say("Course: ACCT");
 await click("ACCT · Accounting");
 await click("Check outcome for Instructor <teacher@example.test> · Section 3");
 await say("Check Canvas status");
 rows.push({mode,calls,text:chat.textContent,outcomeOnly:await p.run("Boolean(pendingProfessorRecovery?.outcomeOnly)")});
 }
 process.stdout.write(JSON.stringify(rows));
""".replace("", ""))
        for row in rows:
            with self.subTest(mode=row['mode']):
                self.assertEqual(row['outcomeOnly'], row['mode'] == 'drift')
                self.assertIn('Check Sent', row['text'])
                self.assertNotIn('unsent wording', row['text'])
                self.assertEqual(row['calls'][-1], {'canvas_action': 'status', 'draft_ticket': 'c' * 32})

    def test_unavailable_canvas_sources_leave_gmail_outcome_unknown(self):
        rows = self.run_script(r"""
 const rows=[];
 for (const stage of ["courses","syllabus","missing-scope"]) {
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
     if(request.course_clue) {
       if(stage==="courses") return null;
       if(stage==="missing-scope") return {status:"canvas-course-scope-missing"};
       return {profile:"canvas-discover-courses-v1",course_clue:"ACCT",
         origin:"https://school.example.test",matches:[{course_id:"82",code:"ACCT",name:"Accounting"}],
         coverage_complete:false};
     }
     if(request.syllabus_course_id) throw Error("synthetic unavailable");
   }}}},"canvas");
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   await p.run('offerProfessorDraftRecovery(addEntry("chat-assistant","Recovery","",""),chatTicket,'+
     '"Office hours","Could we meet?",{outcomeOnly:true,outcomeRecipient:"teacher@example.test"})');
   await say("Recheck saved Gmail outcome");
   await say("Course: ACCT");
   const chat=p.get("chat-transcript"),walk=node=>[node,...node.children.flatMap(walk)];
   if(stage==="syllabus") await walk(chat).find(node=>node.textContent==="ACCT · Accounting" && node.listeners.click).listeners.click();
   rows.push({stage,text:chat.textContent});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(stage=row['stage']):
                self.assertIn('Check Sent for the email outcome', row['text'])
                self.assertNotIn('Nothing was sent', row['text'])

    def test_cancel_after_reopening_unknown_outcome_keeps_check_sent_guidance(self):
        rows = self.run_script(r"""
 const rows=[];
 for (const stage of ["course","lookup"]) {
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
     if(request.course_clue)return {profile:"canvas-discover-courses-v1",course_clue:"ACCT",
       origin:"https://school.example.test",matches:[{course_id:"82",code:"ACCT",name:"Accounting"}],coverage_complete:false};
   }}}},"canvas");
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   await p.run('offerProfessorDraftRecovery(addEntry("chat-assistant","Recovery","",""),chatTicket,'+
     '"Office hours","Could we meet?",{outcomeOnly:true,outcomeRecipient:"teacher@example.test"})');
   await say("Recheck saved Gmail outcome");
   if(stage==="lookup") await say("Course: ACCT");
   await say("Cancel my professor email");
   rows.push({stage,text:p.get("chat-transcript").textContent,pending:await p.run("Boolean(pendingProfessorCourse || pendingProfessorLookup)")});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(stage=row['stage']):
                self.assertFalse(row['pending'])
                self.assertIn('Check Sent for the email outcome', row['text'])
                self.assertNotIn('Nothing was sent', row['text'])
                self.assertNotIn('Nothing was read or sent', row['text'])

    def test_professor_cancel_recovery_releases_claim_and_preserves_outcome_uncertainty(self):
        rows = self.run_script(r"""
 const rows=[];
 for (const [outcomeOnly, mode] of [[false,"released"],[true,"released"],[true,"stale"],[true,"error"]]) {
   const calls=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
     calls.push(request);
     if(mode==="error") throw Error("synthetic bridge refusal");
     return {released:mode==="released"};
   }}}},"canvas messages-professor");
   await p.run(`offerProfessorDraftRecovery(addEntry("chat-assistant","Recovery","",""),chatTicket,
     "Office hours","Could we meet?",{outcomeOnly:${outcomeOnly},outcomeRecipient:"teacher@example.test",
     smsOrigin:{messagesOrigin:"d".repeat(32)}})`);
   p.get("chat-text").value="Cancel my professor email";
   await p.run("sendChat({preventDefault(){}})");
   rows.push({outcomeOnly,mode,calls,pending:await p.run("Boolean(pendingProfessorRecovery)"),
     text:p.get("chat-transcript").textContent});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            self.assertFalse(row['pending'])
            self.assertEqual(row['calls'], [{'messages_professor': 'release', 'messages_origin': 'd' * 32}])
            if row['outcomeOnly']:
                self.assertIn('Check Sent', row['text'])
                self.assertNotIn('Nothing was sent', row['text'])
                if row['mode'] != 'released':
                    self.assertIn('released', row['text'])

    def test_local_professor_cancel_releases_the_exact_messages_course_claim(self):
        row = self.run_script(r"""
 const origin="a".repeat(32), calls=[];
 let claimed=false;
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request);
   if(request.messages_professor==="claim" && !claimed) {
     claimed=true;
     return {profile:"messages-professor-review-v1",messages_origin:origin,text:"Draft an email to my professor."};
   }
   if(request.messages_professor==="release" && request.messages_origin===origin) {
     claimed=false;
     return {released:true};
   }
 }}}},"canvas messages-professor");
 await p.get("chat-messages-professor").listeners.click();
 const pending=await p.run("Boolean(pendingProfessorCourse)");
 p.get("chat-text").value="Cancel my professor email";
 await p.run("sendChat({preventDefault(){}})");
 const after=await p.run("Boolean(pendingProfessorCourse)");
 await p.get("chat-messages-professor").listeners.click();
 process.stdout.write(JSON.stringify({calls,pending,after,reopened:await p.run("Boolean(pendingProfessorCourse)")}));
""")
        self.assertTrue(row['pending'])
        self.assertFalse(row['after'])
        self.assertTrue(row['reopened'])
        self.assertEqual(row['calls'], [
            {'messages_professor': 'claim'},
            {'messages_professor': 'release', 'messages_origin': 'a' * 32},
            {'messages_professor': 'claim'},
        ])

    def test_local_professor_cancel_releases_messages_lookup_after_native_cancel(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const stage of ["lookup","draft","set-aside","set-aside-command","clear-set-aside","clear-draft","clear-release-error"]) {
 const origin="b".repeat(32), calls=[];
 const school="https://school.example.test", canceled=deferred();
 let cancelCount=0;
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request);
   if(request.messages_professor==="claim")
     return {profile:"messages-professor-review-v1",messages_origin:origin,text:"Draft an email to my ACCT professor that I missed class."};
   if(request.messages_professor==="check")return {current:true};
   if(request.course_clue)return {profile:"canvas-discover-courses-v1",course_clue:"ACCT",
     origin:school,matches:[{course_id:"82",code:"ACCT 2301",name:"Accounting"}],coverage_complete:false};
   if(request.syllabus_course_id)return {profile:"canvas-discover-syllabus-v1",origin:school,
     course_id:"82",contacts:[],resource_sha256:"e".repeat(64),draft_ticket:"c".repeat(32),
     teachers:[{name:"Instructor",address:"teacher@example.test",section_id:"3"}],student_sections:["3"]};
   if(request.cancel && ++cancelCount===1 && stage==="clear-draft")return canceled.promise;
   if(request.messages_professor==="release") {
     if(stage==="clear-release-error")throw Error("synthetic unavailable bridge");
     return {released:true};
   }
 }}}},"canvas messages-professor");
 await p.get("chat-messages-professor").listeners.click();
 const chat=p.get("chat-transcript"), walk=node=>[node,...node.children.flatMap(walk)];
 const click=label=>walk(chat).find(node=>node.textContent===label && node.listeners.click).listeners.click();
 if(stage!=="lookup") {
   await click("ACCT 2301 · Accounting");
   await click("Draft to Instructor <teacher@example.test> · Section 3");
   if(stage.includes("set-aside")) await click("Set this professor draft aside");
 }
 const field=stage==="lookup" ? "pendingProfessorLookup" : stage==="draft" || stage==="clear-draft" || stage==="clear-release-error" ? "pendingProfessorWording" : "setAsideProfessorWording";
 const pending=await p.run("Boolean("+field+")");
 let releasedBeforeCancel=false;
 if(stage.startsWith("clear-")) {
   const clear=p.get("chat-clear").listeners.click();
   if(stage==="clear-draft") {
     await Promise.resolve();
     releasedBeforeCancel=calls.some(request=>request.messages_professor==="release");
     await p.get("chat-messages-professor").listeners.click();
     canceled.resolve(null);
   }
   await clear;
 }
 else if(stage==="draft") await click("Cancel this email draft");
 else if(stage==="set-aside") await click("Discard set-aside professor wording");
 else {
   p.get("chat-text").value="Cancel my professor email";
   await p.run("sendChat({preventDefault(){}})");
 }
 rows.push({stage,calls,pending,after:await p.run("Boolean("+field+")"),text:chat.textContent,releasedBeforeCancel,cleared:p.calls.some(call=>call.cmd==="chat-clear")});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            self.assertTrue(row['pending'], row['stage'])
            self.assertFalse(row['after'], row['stage'])
            self.assertFalse(row['releasedBeforeCancel'], row['stage'])
            self.assertEqual(sum(call.get('messages_professor') == 'claim' for call in row['calls']), 1)
            self.assertEqual(row['calls'][-2:], [
                {'cancel': True},
                {'messages_professor': 'release', 'messages_origin': 'b' * 32},
            ])
            if row['stage'].startswith('clear-'):
                self.assertTrue(row['cleared'], row['stage'])
            if row['stage'] == 'clear-release-error':
                self.assertIn('could not be released', row['text'])
            if not row['stage'].startswith('clear-'):
                self.assertIn('You can reopen the Messages request', row['text'])

    def test_configured_messages_review_passes_exact_origin_and_rechecks_revocation(self):
        rows = self.run_script(r"""
 const rows=[];
 const original="Hey VANCE, could you draft an email to my ACCT professor that I cannot attend.";
 const origin="f".repeat(32);
 for(const mode of ["unconfigured","current","revoked","revoked-at-course","declined-course","declined-syllabus"]) {
   const calls=[];
   let allowed=mode!=="revoked";
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
     calls.push(request);
     if(request.messages_professor==="claim")
       return {profile:"messages-professor-review-v1",messages_origin:origin,text:original};
     if(request.messages_professor==="check")return {current:allowed};
     if(request.syllabus_course_id && mode==="declined-syllabus")return {status:"canvas-read-declined",request_available:true};
     if(request.course_clue && mode==="declined-course")return {status:"canvas-read-declined",request_available:true};
     if(request.course_clue)return {profile:"canvas-discover-courses-v1",course_clue:"ACCT",
       matches:[{course_id:"82",code:"ACCT 2301",name:"Accounting"}],coverage_complete:false};
     return null;
   }}}}, mode==="unconfigured" ? "canvas" : "canvas messages-professor");
   const button=p.get("chat-messages-professor");
   const before=calls.length;
   await button.listeners.click?.();
   if(mode==="revoked-at-course") allowed=false;
   const transcript=p.get("chat-transcript"), walk=n=>[n,...n.children.flatMap(walk)];
   const course=walk(transcript).find(n=>n.textContent==="ACCT 2301 · Accounting" && n.listeners.click);
   if(course) await course.listeners.click();
   if(course && mode==="declined-syllabus") await course.listeners.click();
   rows.push({mode,hidden:button.hidden,before,calls,text:transcript.textContent,courseDisabled:course?.disabled});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        hidden, current, revoked, revoked_at_course, declined_course, declined_syllabus = rows
        self.assertTrue(hidden['hidden'])
        self.assertEqual(hidden['calls'], [])
        self.assertFalse(current['hidden'])
        self.assertEqual(current['before'], 0)
        origin = 'f' * 32
        claim = {'messages_professor': 'claim'}
        check = {'messages_professor': 'check', 'messages_origin': origin}
        course = {'course_clue': 'ACCT', 'messages_origin': origin}
        self.assertEqual(current['calls'], [claim, check, course, check, check,
                                           {'syllabus_course_id': '82', 'messages_origin': origin}, check])
        self.assertIn('Hey VANCE, could you draft an email to my ACCT professor that I cannot attend.', current['text'])
        self.assertEqual(revoked['calls'], [claim, check])
        self.assertEqual(revoked_at_course['calls'], [claim, check, course, check, check])
        self.assertEqual(declined_course['calls'], [claim, check, course])
        self.assertIn('You can review the Messages request again', declined_course['text'])
        self.assertEqual(declined_syllabus['calls'], [claim, check, course, check, check,
                                                    {'syllabus_course_id': '82', 'messages_origin': origin}])
        self.assertTrue(declined_syllabus['courseDisabled'])
        self.assertIn('Canvas syllabus review canceled', declined_syllabus['text'])


    def test_setup_instructor_shortcut_explains_missing_configured_scopes(self):
        result = self.run_script(r"""
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){calls.push(request);}}}},
                    "canvas");
 await p.get("setup-canvas-instructor").listeners.click();
 process.stdout.write(JSON.stringify({calls,hidden:p.get("account-setup").hidden,
   message:p.get("setup-canvas-feedback").textContent}));
""")
        self.assertEqual(result['calls'], [])
        self.assertFalse(result['hidden'])
        self.assertIn('permissions needed to find instructors', result['message'])

    def test_professor_syllabus_connection_loss_preserves_only_authored_wording_for_fresh_lookup(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const mode of ["resume","event","superseded-event","late-event","retired","extra","canceled"]){
   const calls=[],origin="https://school.example.test";
   let lookup=0;
   const p=await boot({messageHandlers:{canvasAssignment:{async postMessage(q){
     calls.push(q);
     if(q.course_clue){
       const id=++lookup===1?"82":"83";
       return {profile:"canvas-discover-courses-v1",course_clue:"ACCT",origin,
         coverage_complete:false,matches:[{course_id:id,code:"ACCT 2301",name:"Accounting"}]};
     }
     if(q.syllabus_course_id==="82"){
       if(mode==="canceled")return null;
       if(["event","late-event","superseded-event"].includes(mode)){
         const change="window.dispatchEvent({type:'imperium-canvas-connection-changed',detail:{initial:false}})";
         p.run(change);
         if(mode==="superseded-event")p.run(change);
       }
       if(mode==="late-event")await p.run("clearChat()");
       return {status:"canvas-syllabus-connection-required",...(mode==="extra"?{course_id:"82"}:{})};
     }
     if(q.syllabus_course_id==="83")return {profile:"canvas-discover-syllabus-v1",origin,course_id:"83",
       contacts:[],resource_sha256:"e".repeat(64),draft_ticket:"c".repeat(32),
       teachers:[{name:"New current instructor",address:"teacher@example.test",section_id:"3"}],student_sections:["3"]};
     if(q.message_body)return {profile:"canvas-local-professor-draft-v1",to:"teacher@example.test",
       course_id:"83",subject:q.message_subject,body:q.message_body};
   }}}},"canvas");
   await p.get("skip-account-setup").listeners.click();
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const button=prefix=>walk(chat).findLast(n=>n.listeners.click&&n._text?.startsWith(prefix));
   p.get("chat-text").value="Draft an email to my ACCT professor with subject “Office hours” and message “Could we meet?”";
   await p.run("sendChat({preventDefault(){}})");
   const oldCourse=button("ACCT 2301 · Accounting");
   await oldCourse.listeners.click();
   const setup=button("Open Canvas setup"),before=calls.slice();
   if(mode==="retired")await p.run("clearChat()");
   await setup?.listeners.click();
   await oldCourse.listeners.click();
   const afterSetup=calls.slice();
   await p.get("skip-account-setup").listeners.click();
   const resume=button("Resume professor course lookup");
   await resume?.listeners.click();
   const beforeChoice=calls.slice();
   if(["resume","event"].includes(mode)&&resume){
     await button("ACCT 2301 · Accounting").listeners.click();
     await button("Draft to New current instructor").listeners.click();
     await button("Review local draft").listeners.click();
   }
   rows.push({mode,setup:!!setup,resume:!!resume,before,afterSetup,beforeChoice,calls});
 }
 process.stdout.write(JSON.stringify(rows));
""", canvas_origin="https://school.example.test")
        initial = [{"course_clue": "ACCT"}, {"syllabus_course_id": "82"}]
        for row in rows:
            with self.subTest(mode=row["mode"]):
                mode = row["mode"]
                self.assertEqual(row["before"], initial + ([{"cancel": True}] if mode == "late-event" else []))
                self.assertEqual(row["setup"], mode in ("resume", "event", "retired"))
                self.assertEqual(row["afterSetup"], initial + ([{"cancel": True}] if mode in ("retired", "late-event") else []))
                self.assertEqual(row["resume"], mode in ("resume", "event"))
                after_lookup = row["afterSetup"] + ([{"course_clue": "ACCT"}] if mode in ("resume", "event") else [])
                self.assertEqual(row["beforeChoice"], after_lookup)
                self.assertEqual(row["calls"], after_lookup + ([
                    {"syllabus_course_id": "83"},
                    {"draft_ticket": "c"*32, "teacher_index": 0, "message_subject": "Office hours",
                     "message_body": "Could we meet?", "draft_local_only": True},
                ] if mode in ("resume", "event") else []))

    def test_professor_first_lookup_offers_local_canvas_setup_only_for_connection_required(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const mode of ["required","canceled","extra-field","cleared"]){
   const calls=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(!q.course_clue||mode==="canceled")return null;
     return {status:"canvas-course-connection-required",...(mode==="extra-field"?{identity:"fixture"}:{})};
   }}}},"canvas canvas-instructor-test");
   p.get("account-setup").hidden=true;
   p.get("chat-text").value="Email my ACCT professor.";
   await p.run("sendChat({preventDefault(){}})");
   const chat=p.get("chat-transcript"),walk=node=>[node,...node.children.flatMap(walk)];
   const button=walk(chat).find(node=>node._text==="Open Canvas setup");
   const before=calls.slice();
   if(mode==="cleared")await p.run("clearChat()");
   if(button)await button.listeners.click();
   rows.push({mode,before,calls,offered:!!button,visible:!p.get("account-setup").hidden});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(mode=row["mode"]):
                self.assertEqual(row["before"], [{"course_clue": "ACCT"}])
                self.assertEqual(row["offered"], row["mode"] in ("required", "cleared"))
                self.assertEqual(row["visible"], row["mode"] == "required")
                self.assertFalse(any(call.get("connect") for call in row["calls"]))

    def test_professor_pending_reviews_can_focus_canvas_setup_without_connecting(self):
        rows = self.run_script(r"""
 const rows=[];
 El.prototype.isConnected=true;
 El.prototype.focus=function(){this.focused=true;};
 for(const mode of ["current","changed","cleared"]){
   const calls=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     return q.course_clue?{status:"canvas-course-connection-required"}:null;
   }}}},"canvas canvas-instructor-test");
   p.get("account-setup").hidden=true;
   p.get("chat-text").value="Email my ACCT professor.";
   await p.run("sendChat({preventDefault(){}})");
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const find=(root,label)=>walk(root).find(n=>n._text===label&&n.listeners.click);
   const setup=find(chat,"Open Canvas setup"),list=p.get("chat-pending-review-list");
   p.get("chat-pending-reviews").open=true;p.run("renderPendingChatReviewPanel()");
   const jump=find(list,"Go to Canvas setup");
   if(mode==="changed")p.run("window.dispatchEvent({type:'imperium-canvas-connection-changed',detail:{}})");
   if(mode==="cleared")await p.run("clearChat()");
   const before=calls.slice();
   jump?.listeners.click();
   rows.push({mode,jump:!!jump,focus:setup.focused===true,hidden:p.get("account-setup").hidden,
              listed:!!find(list,"Go to Canvas setup"),before,calls});
 }
 process.stdout.write(JSON.stringify(rows));
""", canvas_origin="https://school.example.test")
        for row in rows:
            with self.subTest(mode=row["mode"]):
                self.assertTrue(row["jump"])
                self.assertEqual(row["focus"], row["mode"] == "current")
                self.assertEqual(row["listed"], row["mode"] == "current")
                self.assertTrue(row["hidden"])
                self.assertEqual(row["before"], row["calls"])

    def test_professor_resume_after_canvas_setup_requires_an_exact_fresh_choice(self):
        rows = self.run_script(r"""
 const rows=[],origin="https://school.example.test";
 for(const mode of ["ready","typed","pending-reviews","typed-stale","changed","cleared","stopped","new-setup","new-command","composer","foreign"]){
   const calls=[];
   let lookups=0;
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(q.connect)return {profile:"canvas-connection-message-v1",message:"Canvas connected."};
     if(q.course_clue){
       if(++lookups===1)return {status:"canvas-course-connection-required"};
       return {profile:"canvas-discover-courses-v1",course_clue:q.course_clue,
         origin:mode==="foreign"?"https://other.example.test":origin,
         matches:[{course_id:"82",code:"ACCT",name:"Accounting"}],coverage_complete:false};
     }
     if(q.syllabus_course_id)return {profile:"canvas-discover-syllabus-v1",origin,
       course_id:"82",contacts:[],resource_sha256:"e".repeat(64),draft_ticket:"c".repeat(32),
       teachers:[{name:"Instructor",address:"teacher@example.test",section_id:"3"}],student_sections:["3"]};
   }}}},"canvas canvas-instructor-test");
   p.get("account-setup").hidden=true;
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const button=label=>walk(chat).find(n=>n._text===label&&n.listeners.click);
   const click=id=>p.get(id).listeners.click();
   const send=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   const changed=()=>p.run("window.dispatchEvent({type:'imperium-canvas-connection-changed',detail:{}})");
   await send("Email my ACCT professor with subject “Office hours” and message “Can we meet?”");
   await button("Open Canvas setup").listeners.click();
   await click("setup-canvas");
   await changed();
   await click("skip-account-setup");
   const resume=button("Resume professor course lookup"),before=calls.slice();
   if(mode==="changed"||mode==="typed-stale")await changed();
   if(mode==="cleared")await p.run("clearChat()");
   if(mode==="stopped")await p.run("stopModel()");
   if(mode==="new-setup"){await click("open-account-setup");await click("skip-account-setup");}
   if(mode==="new-command")await send("Show chat commands.");
   if(mode==="pending-reviews")await send("Show pending chat reviews.");
   const registered=p.run('pendingChatReviewSteps().some(step=>step.label==="Go to professor course lookup")');
   if(mode==="composer"){
     p.get("chat-text").value="Keep my new draft";
     p.get("chat-pending-reviews").open=true;
     p.run("renderPendingChatReviewPanel()");
   }
   if(mode.startsWith("typed"))await send("Resume professor course lookup.");
   if(resume){await resume.listeners.click();await resume.listeners.click();}
   const after=calls.slice();
   if(["ready","typed","pending-reviews"].includes(mode)){
     await button("ACCT · Accounting")?.listeners.click();
     await button("Draft to Instructor <teacher@example.test> · Section 3")?.listeners.click();
   }
   rows.push({mode,before,after,registered,offered:!!resume,fields:walk(chat).map(n=>n.value),
              panel:p.get("chat-pending-review-list").textContent,text:chat.textContent,composer:p.get("chat-text").value,calls});
 }
 process.stdout.write(JSON.stringify(rows));
""", canvas_origin="https://school.example.test")
        for row in rows:
            with self.subTest(mode=row["mode"]):
                self.assertTrue(row["offered"])
                self.assertEqual(row["before"], [{"course_clue": "ACCT"}, {"connect": True}])
                expected = 2 if row["mode"] in ("ready", "typed", "pending-reviews", "foreign") else 1
                self.assertEqual(sum("course_clue" in q for q in row["after"]), expected)
                self.assertFalse(any("message_body" in q for q in row["calls"]))
                active = ("ready", "typed", "pending-reviews", "composer", "foreign")
                self.assertEqual(row["registered"], row["mode"] in active)
                if row["mode"] == "pending-reviews":
                    self.assertIn("Resume the professor course lookup after Canvas setup.", row["text"])
                if row["mode"] in ("ready", "typed", "pending-reviews"):
                    self.assertIn("Office hours", row["fields"])
                    self.assertIn("Can we meet?", row["fields"])
                if row["mode"] == "typed-stale":
                    self.assertIn("No professor course lookup is ready to resume", row["text"])
                if row["mode"] == "foreign":
                    self.assertIn("did not match this window", row["text"])
                if row["mode"] == "composer":
                    self.assertEqual(row["composer"], "Keep my new draft")
                    self.assertIn("Go to professor course lookup", row["panel"])

    def test_first_launch_instructor_can_restart_after_setup_change(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const command of ["Who teaches my class?","Who teaches my ACCT class?"]){
   const calls=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     return {profile:"canvas-discover-courses-v1",origin:"https://school.example.test",
       course_clue:q.course_clue,coverage_complete:false,matches:[{course_id:"82",code:"ACCT",name:"Accounting"}]};
   }}}},"canvas canvas-instructor-test");
   const click=id=>p.get(id).listeners.click();
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   await click("skip-account-setup");
   await say(command);
   await click("open-account-setup");
   await click("setup-canvas-instructor");
   const closed=p.get("account-setup").hidden;
   const previous=calls.length;
   await say("Course: HISTORY");
   rows.push({closed,initial:calls.slice(0,previous),followup:calls.slice(previous)});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(rows, [
            {'closed': True, 'initial': [], 'followup': [{'course_clue': 'HISTORY'}]},
            {'closed': True, 'initial': [{'course_clue': 'ACCT'}, {'cancel': True}],
             'followup': [{'course_clue': 'HISTORY'}]},
        ])

    def test_first_launch_instructor_handoff_requires_a_course_before_native_lookup(self):
        result = self.run_script("""
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request);
   if(request.connect)return {profile:"canvas-connection-message-v1",message:"Canvas signed in. Course access is not enabled."};
   return {status:"canvas-course-scope-missing"};
 }}}},"canvas canvas-instructor-test");
 const click=id=>p.get(id).listeners.click(), transcript=p.get("chat-transcript");
 await click("setup-canvas");
 const feedback=p.get("setup-canvas-feedback").textContent;
 const afterSignIn=calls.length;
 await click("setup-canvas-instructor");
 const afterHandoff=calls.length, prompt=transcript.textContent;
 p.get("chat-text").value="Course: ACCT";
 await p.run("sendChat({preventDefault(){}})");
 process.stdout.write(JSON.stringify({afterSignIn,afterHandoff,feedback,prompt,calls,result:transcript.textContent,hidden:p.get("account-setup").hidden}));
""")
        self.assertEqual(result["afterSignIn"], 1)
        self.assertEqual(result["afterHandoff"], 1)
        self.assertEqual(result["calls"], [{"connect": True}, {"course_clue": "ACCT"}])
        self.assertIn("Course access is not enabled", result["feedback"])
        self.assertIn("VANCE asks before reading Canvas", result["prompt"])
        self.assertTrue(result["hidden"])
        self.assertIn("Ask your school administrator", result["result"])

    def test_first_launch_canvas_status_is_explicit_and_drops_late_feedback(self):
        result = self.run_script("""
 const calls=[], pending=deferred();
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request);
   return calls.length===1 ? pending.promise :
     {profile:"canvas-connection-message-v1",message:"Canvas is connected at school.example.test."};
 }}}},"canvas");
 const click=id=>p.get(id).listeners.click(), feedback=p.get("setup-canvas-feedback");
 const initial=calls.length, checking=click("setup-canvas-status");
 const busy=p.get("setup-canvas-status").disabled;
 await click("skip-account-setup");
 await click("open-account-setup");
 pending.resolve({profile:"canvas-connection-message-v1",message:"Retired Canvas feedback"});
 await checking;
 const late=feedback.textContent;
 await click("setup-canvas-status");
 process.stdout.write(JSON.stringify({initial,calls,busy,late,message:feedback.textContent,commands:p.calls.map(q=>q.cmd)}));
""")
        self.assertEqual(result, dict(initial=0, calls=[{"canvas_action":"status"}] * 2,
                                     busy=True, late="", message="Canvas is connected at school.example.test.",
                                     commands=["model-status"]))

    def test_reopened_setup_clears_previous_canvas_and_gmail_status(self):
        result = self.run_script(r"""
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request);
   const message=request.canvas_action ? "Canvas is connected." : "Gmail is connected.";
   return {profile:"canvas-connection-message-v1",message};
 }}}},"canvas gmail");
 const click=id=>p.get(id).listeners.click();
 const feedback=()=>["canvas","gmail"].map(provider=>p.get("setup-"+provider+"-feedback").textContent);
 await click("setup-canvas-status");
 await click("setup-gmail-status");
 const checked=feedback();
 await click("skip-account-setup");
 await click("open-account-setup");
 process.stdout.write(JSON.stringify({checked,reopened:feedback(),calls}));
""")
        self.assertEqual(result['checked'], ['Canvas is connected.', 'Gmail is connected.'])
        self.assertEqual(result['reopened'], ['', ''])
        self.assertEqual(result['calls'], [{'canvas_action': 'status'}, {'gmail_action': 'status'}])

    def test_first_launch_keeps_separate_account_choices_and_feedback(self):
        result=self.run_script("""
 const calls=[];
 const bridge={messageHandlers:{canvasAssignment:{async postMessage(request){
  calls.push(request);
  const message=request.connect?"Canvas review closed":request.gmail_action?"Gmail sender review closed":
    request.inbox_action?"Inbox connected as inbox@example.test":"Calendar connected as schedule@example.test";
  return {profile:"canvas-connection-message-v1",message};
 }}}};
 const p=await boot(bridge,"canvas gmail gmail-inbox google-calendar");
 const setup=p.get("account-setup"), hidden=[];
 const click=id=>p.get(id).listeners.click();
 const feedback=()=>["canvas","gmail","inbox","calendar"].map(id=>p.get("setup-"+id+"-feedback").textContent);
 const before={requests:calls.length,feedback:feedback(),setup:setup.hidden};
 await click("setup-canvas");await click("setup-gmail");await click("inbox-status");await click("calendar-status");
 await click("skip-account-setup");await click("inbox-connect");await click("calendar-connect");
 const afterSkip={requests:calls.length,hidden:setup.hidden};
 await click("open-account-setup");
 for(const flags of ["","canvas","gmail-inbox","google-calendar","gmail"]){
  const view=await boot(bridge,flags);
  hidden.push(["setup-canvas-group","setup-google-group","setup-gmail-controls",
              "setup-gmail-inbox","setup-google-calendar"].map(id=>view.get(id).hidden));
 }
 const previousFeedback=feedback(),reopened=!setup.hidden,modelCalls=p.calls.map(call=>call.cmd);
 await p.run("clearChat()");
 process.stdout.write(JSON.stringify({before,calls,afterSkip,feedback:previousFeedback,cleared:feedback(),hidden,reopened,
                                      modelCalls}));
""")
        self.assertEqual(result['before'],dict(requests=0,feedback=['']*4,setup=False))
        self.assertEqual(result['calls'],[{'connect':True},{'gmail_action':'connect'},
                                         {'inbox_action':'status'},{'calendar_action':'status'},{'cancel':True}])
        self.assertEqual(result['afterSkip'],dict(requests=4,hidden=True))
        self.assertTrue(result['reopened'])
        self.assertEqual(result['modelCalls'],['model-status'])
        self.assertEqual(result['cleared'],['']*4)
        self.assertEqual(result['feedback'],['']*4)
        self.assertEqual(result['hidden'],[
            [True,True,True,True,True], [False,True,True,True,True],
            [True,False,True,False,True], [True,False,True,True,False], [True,False,False,True,True],
        ])

    def test_day_request_with_any_selection_clarifies_without_model_or_mutation(self):
        rows=self.run_script(r'''
 const rows=[];
 for(const kind of ['text','message','calendar','canvas']){
  for(const draft of [false,true]){
   for(const question of ['Organize my day?','organize my day','make a study plan']){
   const p=await boot();p.run('activeAttachment='+JSON.stringify({id:'synthetic',filename:'fixture',kind}));
   if(draft)p.run('planningDraft={id:"existing",version:7}');
   p.get('chat-text').value=question;await p.run('sendChat({preventDefault(){}})');
   rows.push({kind,draft,question,calls:p.calls.map(x=>x.cmd),text:p.get('chat-transcript').textContent,selection:p.run('activeAttachment'),review:p.run('planningDraft'),composer:p.get('chat-text').value});
   }
  }
 }
 process.stdout.write(JSON.stringify(rows));''')
        for row in rows:
            with self.subTest(kind=row['kind'],draft=row['draft']):
                self.assertEqual(row['calls'],['model-status'])
                self.assertIn('plan my reviewed tasks',row['text'])
                self.assertIn('selected',row['text']);self.assertEqual(row['selection']['id'],'synthetic')
                self.assertEqual(row['review'],{'id':'existing','version':7} if row['draft'] else None)
                self.assertEqual(row['composer'],row['question'])

    def test_explicit_reviewed_proposal_works_with_selection_and_keeps_open_review(self):
        rows=self.run_script(r'''
 const rows=[];
 for(const kind of ['text','message','calendar','canvas']){
  const p=await boot();p.run('activeAttachment='+JSON.stringify({id:'synthetic',filename:'fixture',kind})+';planningDraft={id:"open-review",version:3};modelState="error"');
  p.handlers['reviewed-day-plan']=()=>({status:'answered',tool:'day.reviewed',authority:'read-only-tools',reply:'CURRENT_REVIEWED_ONLY',data:{}});
  p.get('chat-text').value='plan my reviewed tasks';await p.run('sendChat({preventDefault(){}})');
  rows.push({kind,calls:p.calls.map(x=>x.cmd),review:p.run('planningDraft'),selection:p.run('activeAttachment'),text:p.get('chat-transcript').textContent});
 }
 process.stdout.write(JSON.stringify(rows));''')
        for row in rows:
            self.assertEqual(row['calls'],['model-status','reviewed-day-plan'])
            self.assertEqual(row['review'],{'id':'open-review','version':3})
            self.assertEqual(row['selection']['id'],'synthetic');self.assertIn('CURRENT_REVIEWED_ONLY',row['text'])
            self.assertIn('has not been saved',row['text'])

    def test_overnight_request_uses_local_briefing_with_explicit_coverage(self):
        row = self.run_script(r'''
 const p=await boot();
 p.run('modelState="error"');
 p.handlers["local-day-briefing"]=()=>({status:"answered",tool:"day.reviewed",
  authority:"read-only-tools",reply:"No current reviewed inputs",effects:[],data:{effects:[]}});
 p.get("chat-text").value="Hey Vance, can you tell me what happened overnight?";
 await p.run("sendChat({preventDefault(){}})");
 const transcript=p.get("chat-transcript");
 const briefing=transcript.children.find(node=>node.className==="chat-assistant");
 const walk=node=>[node,...node.children.flatMap(walk)];
 const update=walk(briefing).find(node=>node.textContent==="Update the briefing when I save or remove reviewed planning inputs");
 await update.listeners.click();
 p.run('refreshBriefingAfterReviewChange("saved")');
 await flush();
 const refreshed=transcript.children.find(node=>node.textContent.startsWith("Updated daily briefing"));
 process.stdout.write(JSON.stringify({calls:p.calls.map(call=>call.cmd),text:briefing?.textContent,refreshed:refreshed?.textContent}));
''')
        self.assertEqual(row['calls'], ['model-status', 'local-day-briefing', 'local-day-briefing'])
        self.assertIn('No current reviewed inputs', row['text'])
        self.assertIn('I haven’t checked overnight news, markets, business records or completed work.', row['text'])
        self.assertIn('I haven’t checked overnight news, markets, business records or completed work.', row['refreshed'])

    def test_opted_in_briefing_return_waits_for_local_chat_to_finish(self):
        rows = self.run_script(r"""
 const assert=require("node:assert/strict"),rows=[];
 for(const mode of ["ready","cancel","re-enabled","left-again","setup","clear","short","duplicate"]){
 const p=await boot(),chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
 const plan={status:"answered",tool:"day.reviewed",authority:"read-only-tools",reply:"Synthetic reviewed plan",
   effects:[],data:{coverage:"no reviewed rows selected",effects:[]}};
 p.handlers["local-day-briefing"]=()=>plan;
 p.get("chat-text").value="Show my daily briefing";
 await p.run("sendChat({preventDefault(){}})");
 const toggle=walk(chat).find(n=>n._text==="Refresh briefing when I return after 15 minutes"&&n.listeners.click);
 await toggle.listeners.click();
 const held=deferred(), entered=deferred();
 p.handlers["review-inspect"]=()=>{entered.resolve();return held.promise;};
 p.get("chat-text").value="Show reviewed planning";
 const reading=p.run("sendChat({preventDefault(){}})");
 await entered.promise;
 p.run("Date.now=()=>1700000000000;window.dispatchEvent({type:'blur'});");
 p.run("Date.now=()=>"+(mode==="short"?1700000899999:1700000900000));
 await p.run("window.onFocus()");
 if(mode==="duplicate")await p.run("window.onFocus()");
 assert.equal(p.calls.filter(q=>q.cmd==="local-day-briefing").length,1);
 if(mode==="cancel"||mode==="re-enabled")await toggle.listeners.click();
 if(mode==="re-enabled")await toggle.listeners.click();
 if(mode==="left-again")p.run("window.dispatchEvent({type:'blur'});");
 if(mode==="setup")await p.get("open-account-setup").listeners.click();
 if(mode==="clear")await p.run("clearChat()");
 held.resolve({items:[]});
 await reading;
 await flush();
 rows.push({mode,text:chat.textContent,calls:p.calls.map(q=>q.cmd)});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(mode=row["mode"]):
                mode = row["mode"]
                should_refresh = mode in ("ready", "duplicate")
                self.assertEqual(row["calls"].count("local-day-briefing"), 2 if should_refresh else 1)
                self.assertEqual("Updated daily briefing" in row["text"], should_refresh)
                self.assertTrue(set(row["calls"]) <= {"model-status", "local-day-briefing",
                                                      "review-inspect", "review-read", "chat-clear"})
                if should_refresh:
                    self.assertEqual(row["calls"][-3:], ["review-inspect", "review-read", "local-day-briefing"])

    def test_local_briefing_return_is_independent_of_connector_status_only(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const mode of ["ordinary","calendar","gmail","off","short","late-short","setup","clear","blur-again"]){
   const native=[],entered=deferred(),release=deferred(),gmail=mode==="gmail";
   const hold=["late-short","setup","clear","blur-again"].includes(mode);
   let clock=1700000000000, checks=0;
   const p=await boot({messageHandlers:{canvasAssignment:{async postMessage(q){
     native.push(q);
     const action=q.inbox_action||q.calendar_action;
     if(action==="status"&&++checks===1&&hold){entered.resolve();await release.promise;}
     return {profile:gmail?"inbox-connection-status-v1":"calendar-connection-status-v1",
       phase:action==="status"?"connected":"exchanging",message:"Synthetic status"};
   }}}},gmail?"gmail-inbox":"google-calendar");
   await p.get("skip-account-setup").listeners.click();
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const button=label=>walk(chat).find(n=>n._text===label&&n.listeners.click);
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   p.handlers["local-day-briefing"]=()=>({status:"answered",tool:"day.reviewed",authority:"read-only-tools",
     reply:"Reviewed local briefing only",effects:[],data:{effects:[]}});
   await say("Show my daily briefing");
   await button("Refresh briefing when I return after 15 minutes").listeners.click();
   if(!["ordinary","short"].includes(mode))await say(gmail?"Preview my Gmail inbox":"Read Google Calendar");
   if(mode==="off")await button("Turn off briefing refresh on return").listeners.click();
   const setClock=()=>p.run("Date.now=()=>"+clock);
   setClock();p.run("window.dispatchEvent({type:'blur'})");
   clock+=["short","late-short"].includes(mode)?899000:901000;
   setClock();
   const returned=p.run("window.onFocus()");
   if(hold){
     await entered.promise;
     if(mode==="late-short"){clock+=2000;setClock();}
     if(mode==="setup")await p.get("open-account-setup").listeners.click();
     if(mode==="clear")await p.run("clearChat()");
     if(mode==="blur-again")p.run("window.dispatchEvent({type:'blur'})");
     release.resolve();
   }
   await returned;
   await flush();
   if(!["setup","clear","blur-again"].includes(mode))await p.run("window.onFocus()");
   await flush();
   rows.push({mode,native,reads:p.calls.filter(q=>q.cmd==="local-day-briefing").length,
     published:chat.textContent.includes("Updated daily briefing")});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(mode=row["mode"]):
                mode = row["mode"]
                updated = mode in ("ordinary", "calendar", "gmail")
                self.assertEqual(row["reads"], 2 if updated else 1)
                self.assertEqual(row["published"], updated)
                field = "inbox_action" if mode == "gmail" else "calendar_action"
                expected = [] if mode in ("ordinary", "short") else [
                    {field: "read"}, {field: "status"},
                ]
                self.assertEqual([q for q in row["native"] if q != {"cancel": True}], expected)

    def test_conflict_review_explains_reviewed_result_size_limit(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const mode of ["rolling","date"]){
   const p=await boot(),chat=p.get("chat-transcript");
   const refused=()=>({status:"rejected",reason:"agent-context-too-large",authority:"text-only"});
   p.handlers["reviewed-day-briefing"]=p.handlers["reviewed-plan-on-date"]=refused;
   p.get("chat-text").value="Do any of my reviewed commitments overlap"+
     (mode==="date"?" on 2031-07-15 in UTC?":"?");
   await p.run("sendChat({preventDefault(){}})");
   rows.push({mode,text:chat.textContent,calls:p.calls.map(q=>q.cmd)});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(mode=row["mode"]):
                dated = row["mode"] == "date"
                self.assertEqual(row["calls"], ["model-status", "reviewed-plan-on-date" if dated else
                                                "reviewed-day-briefing"])
                self.assertIn("too large to check in one view", row["text"])
                self.assertIn("inspect individual commitments" if dated else "Ask about a specific date", row["text"])
                self.assertNotIn("No fixed overlaps", row["text"])

    def test_empty_conflict_check_explains_missing_reviewed_context(self):
        from datetime import datetime, timezone
        from evidence.run_reviewed_next_step_http import admit
        from tests.test_local_work_exclusion_peer import HTTPTests

        fixture = HTTPTests()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        fixture.server.agent.clock = lambda: datetime(2031, 7, 15, 14, tzinfo=timezone.utc)
        broker = fixture.server.broker
        dated = {"cmd": "reviewed-plan-on-date", "day": "2031-07-15", "zone": "UTC"}
        replies = {}
        for spec in (dated, {"cmd": "reviewed-day-briefing"}):
            status, plan = fixture.post(spec)
            self.assertEqual(status, 200)
            self.assertEqual(plan["data"]["coverage"], "no reviewed rows selected")
            replies[spec["cmd"]] = plan
        admit(broker, "available", title="Synthetic available class", role="fixed-event",
              start="2031-07-15T15:00:00Z", end="2031-07-15T16:00:00Z",
              earliest=None, deadline=None, minutes=None, work_key=None)
        status, existing = fixture.post(dated)
        self.assertEqual(status, 200)
        payload = dict(replies=replies, existing=existing)
        rows = self.run_script("const f="+json.dumps(payload)+";"+r"""
 const assert=require("node:assert/strict"),rows=[];
 for(const mode of ["rolling-empty","dated-empty","single"]){
   const p=await boot(),chat=p.get("chat-transcript");
   for(const [route,result] of Object.entries(f.replies))
     p.handlers[route]=()=>mode==="single"?f.existing:result;
   p.get("chat-text").value="Show fixed conflicts in my reviewed plan"+
     (mode==="rolling-empty"?"":" on 2031-07-15 in UTC");
   await p.run("sendChat({preventDefault(){}})");
   rows.push({mode,text:chat.textContent,calls:p.calls.map(q=>q.cmd)});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(mode=row["mode"]):
                mode = row["mode"]
                self.assertEqual(row["calls"], ["model-status", "reviewed-day-briefing" if mode == "rolling-empty"
                                                else "reviewed-plan-on-date"])
                self.assertEqual("No current reviewed commitments are available to compare" in row["text"], mode != "single")
                self.assertEqual("No fixed overlaps were found" in row["text"], mode == "single")
                if mode == "dated-empty":
                    self.assertIn("remaining local day", row["text"])
        self.assertFalse(broker.effects())
        self.assertFalse(fixture.predictor.requests)

    def test_plain_language_fixed_conflicts_uses_only_reviewed_local_scope(self):
        rows = self.run_script(r"""
 const results=[];
 for(const [mode,question] of [
   ["rolling","Do any of my reviewed commitments overlap?"],
   ["local","Do any of my reviewed commitments overlap tomorrow?"],
   ["named","Do any reviewed commitments overlap today in Pacific/Honolulu?"],
   ["existing","Show fixed conflicts in my reviewed plan on 2031-07-15 in UTC"],
   ["short","Review fixed conflicts in my reviewed plan tomorrow"],
   ["invalid","Do any reviewed commitments overlap on 2031-02-30?"],
   ["generic","Can you explain why meetings overlap?"],
 ]){
   const p=await boot();
   p.run('Date=class extends Date {constructor(...args){super(...(args.length?args:["2031-07-15T01:00:00Z"]));}}');
   p.get("chat-text").value=question;
   await p.run("sendChat({preventDefault(){}})");
   results.push({mode,calls:p.calls,chat:p.get("chat-transcript").textContent,
     zone:p.run("Intl.DateTimeFormat().resolvedOptions().timeZone")});
 }
 process.stdout.write(JSON.stringify(results));
""")
        for row in rows:
            with self.subTest(mode=row["mode"]):
                calls = row["calls"][1:]
                mode = row["mode"]
                if mode == "rolling":
                    self.assertEqual(calls, [{"cmd": "reviewed-day-briefing"}])
                elif mode in ("local", "short"):
                    self.assertEqual(len(calls), 1)
                    current = calls[0]
                    from datetime import datetime, timedelta, timezone
                    from imperium.planning_time import _zone
                    day = (datetime(2031, 7, 15, 1, tzinfo=timezone.utc)
                           .astimezone(_zone(row["zone"])).date() + timedelta(days=1)).isoformat()
                    self.assertEqual(current, {"cmd": "reviewed-plan-on-date", "day": day, "zone": row["zone"]})
                elif mode == "named":
                    self.assertEqual(calls, [{"cmd": "reviewed-plan-on-date",
                                             "day": "2031-07-14", "zone": "Pacific/Honolulu"}])
                elif mode == "existing":
                    self.assertEqual(calls, [{"cmd": "reviewed-plan-on-date", "day":"2031-07-15", "zone":"UTC"}])
                elif mode == "invalid":
                    self.assertEqual(calls, [])
                    self.assertIn("Choose a valid date and time zone", row["chat"])
                else:
                    self.assertFalse(any(call["cmd"].startswith("reviewed-") for call in calls))

    def test_conflict_review_queue_refuses_a_changed_civil_day_span(self):
        from datetime import datetime, timezone
        from evidence.run_reviewed_next_step_http import admit
        from tests.test_local_work_exclusion_peer import HTTPTests

        fixture = HTTPTests()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        fixture.server.agent.clock = lambda: datetime(2031, 7, 15, 14, tzinfo=timezone.utc)
        broker = fixture.server.broker
        for number, start in enumerate(("15:00", "15:30"), 1):
            admit(broker, f"related-{number}", title=f"Synthetic competing review {number}", role="fixed-event",
                  work_key="shared-synthetic", start=f"2031-07-15T{start}:00Z", end="2031-07-15T17:00:00Z",
                  earliest=None, deadline=None, minutes=None)
        expected = dict(cmd="reviewed-plan-on-date", day="2031-07-15", zone="America/Chicago")
        status, plan = fixture.post(expected)
        self.assertEqual(status, 200)
        self.assertEqual(len(plan["data"]["conflicts"]), 1)
        rows = self.run_script("const fixture="+json.dumps(plan)+";"+r"""
 const assert=require("node:assert/strict"),rows=[];
 for(const mode of ["exact","opening-shifted","closing-shifted"]){
 const p=await boot(),chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
 let reads=0;
 p.handlers["reviewed-plan-on-date"]=()=>{
   const result=JSON.parse(JSON.stringify(fixture));
   if(++reads===2){
     if(mode==="opening-shifted")result.data.selected_day.day_start="2031-07-15T05:01:00Z";
     if(mode==="closing-shifted")result.data.selected_day.end="2031-07-16T04:59:00Z";
   }
   return result;
 };
 p.get("chat-text").value="Show fixed conflicts in my reviewed plan on 2031-07-15 in America/Chicago";
 await p.run("sendChat({preventDefault(){}})");
 const open=walk(chat).find(n=>n._text==="Open current planning review queue"&&n.listeners.click);
 assert.ok(open);
 await open.listeners.click();
 rows.push({mode,text:chat.textContent,calls:p.calls});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(mode=row["mode"]):
                exact = row["mode"] == "exact"
                self.assertEqual(row["calls"], [{"cmd": "model-status"}, expected, expected])
                self.assertEqual("Synthetic competing review 1" in row["text"], exact)
                self.assertEqual("open the review queue for that date" in row["text"], not exact)
        self.assertFalse(broker.effects())

    def test_dated_conflict_limits_offer_only_the_same_reviewed_source_window(self):
        from datetime import datetime, timezone
        from evidence.run_reviewed_next_step_http import admit
        from tests.test_local_work_exclusion_peer import HTTPTests

        fixture = HTTPTests()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        fixture.server.agent.clock = lambda: datetime(2031, 7, 15, 14, tzinfo=timezone.utc)
        broker = fixture.server.broker
        fixed = dict(role="fixed-event", earliest=None, deadline=None, minutes=None)
        for key, title, time, work_key in [
            ("present", "Synthetic reviewed class", "15:00", None),
            ("revoked", "Withdrawn fixture", "15:30", None),
            ("claim-first", "Synthetic claim A", "16:00", "related-fixture"),
            ("claim-second", "Synthetic claim B", "16:30", "related-fixture"),
        ]:
            admit(broker, key, title=title, work_key=work_key, **fixed,
                  start=f"2031-07-15T{time}:00Z", end="2031-07-15T17:00:00Z")
        broker.revoke("revoked")
        payload = dict(token=fixture.server.token,
                       origin=f"http://127.0.0.1:{fixture.server.bound_port}")
        row = self.run_script("const f="+json.dumps(payload)+";"+r"""
 const assert=require("node:assert/strict");
 const p=await boot(),chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
 p.handlers["reviewed-plan-on-date"]=async body=>{
   const response=await fetch(f.origin+"/api",{method:"POST",body:JSON.stringify(body),headers:{
     "Content-Type":"application/json","Origin":f.origin,"Sec-Fetch-Site":"same-origin","X-Imperium-Session":f.token}});
   if(!response.ok)throw Error("HTTP "+response.status);
   return response.json();
 };
 const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
 await say("Show fixed conflicts in my reviewed plan on 2031-07-15 in America/Chicago");
 assert.match(chat.textContent,/remaining local day/);
 assert.match(chat.textContent,/Some reviewed inputs were unavailable/);
 assert.match(chat.textContent,/Related reviewed claims need a source selection/);
 const coverage=walk(chat).find(n=>n._text==="Check current planning source coverage"&&n.listeners.click);
 assert.ok(coverage);
 assert.equal(p.calls.length,2);
 await coverage.listeners.click();
 const card=chat.children.find(n=>n.textContent.startsWith("Reviewed planning coverage"));
 assert.ok(card?.textContent.includes("2031-07-15 · America/Chicago"));
 assert.ok(card.textContent.includes("1 unavailable or stale"));
 const queue=walk(chat).find(n=>n._text==="Open current planning review queue"&&n.listeners.click);
 assert.ok(queue);
 await queue.listeners.click();
 const sources=chat.children.find(n=>n.textContent.startsWith("Planning review queue · 2031-07-15"));
 assert.match(sources?.textContent,/Synthetic claim A/);
 assert.match(sources?.textContent,/Synthetic claim B/);
 assert.match(sources?.textContent,/America\/Chicago/);
 assert.doesNotMatch(chat.textContent,/Withdrawn fixture/);
 await say("Show fixed conflicts in my reviewed plan on 2031-07-16 in America/Chicago");
 const calls=p.calls.length;
 await coverage.listeners.click();
 await queue.listeners.click();
 assert.equal(p.calls.length,calls);
 process.stdout.write(JSON.stringify({calls:p.calls}));
""")
        first = dict(cmd="reviewed-plan-on-date", day="2031-07-15", zone="America/Chicago")
        self.assertEqual(row["calls"], [{"cmd": "model-status"}, first, first, first, dict(first, day="2031-07-16")])
        self.assertFalse(broker.effects())
        self.assertFalse(fixture.predictor.requests)

    def test_current_briefing_opens_reviewed_overlaps_without_a_second_plan_read(self):
        from datetime import datetime, timezone
        from evidence.run_reviewed_next_step_http import admit
        from tests.test_local_work_exclusion_peer import HTTPTests

        fixture = HTTPTests()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        fixture.server.agent.clock = lambda: datetime(2031, 7, 15, 14, tzinfo=timezone.utc)
        broker = fixture.server.broker
        fixed = dict(role="fixed-event", earliest=None, deadline=None, minutes=None, work_key=None)
        first = admit(broker, "briefing-first", title="Synthetic first appointment", **fixed,
                      start="2031-07-15T15:00:00Z", end="2031-07-15T16:00:00Z")
        second = admit(broker, "briefing-second", title="Synthetic second appointment", **fixed,
                       start="2031-07-15T15:30:00Z", end="2031-07-15T16:30:00Z")
        payload = dict(first=first, second=second, token=fixture.server.token,
                       origin=f"http://127.0.0.1:{fixture.server.bound_port}")
        row = self.run_script("const f="+json.dumps(payload)+";"+r"""
 const assert=require("node:assert/strict"),p=await boot(),chat=p.get("chat-transcript");
 const walk=n=>[n,...n.children.flatMap(walk)],doc=p.run("document");
 El.prototype.focus=function(){doc.activeElement=this;};
 const post=async body=>{
   const response=await fetch(f.origin+"/api",{method:"POST",body:JSON.stringify(body),headers:{
     "Content-Type":"application/json","Origin":f.origin,"Sec-Fetch-Site":"same-origin","X-Imperium-Session":f.token}});
   if(!response.ok)throw Error("HTTP "+response.status);
   return response.json();
 };
 p.handlers["local-day-briefing"]=post;
 p.handlers["review-read"]=post;
 const say=async()=>{
   p.get("chat-text").value="Show my daily briefing";
   await p.run("sendChat({preventDefault(){}})");
 };
 const button=(root,label)=>walk(root).find(n=>n._text===label&&n.listeners.click);
 const conflicts=()=>chat.children.filter(n=>n.textContent.startsWith("Fixed scheduling conflicts"));
 await say();
 const lastBrief=()=>chat.children.filter(n=>n.textContent.startsWith("Daily briefing")).at(-1);
 let firstBrief=lastBrief();
 const open=button(firstBrief,"Review fixed overlaps in this briefing");
 assert.ok(open);
 assert.equal(conflicts().length,0);
 open.focus();
 await open.listeners.click();
 await open.listeners.click();
 assert.equal(conflicts().length,1);
 const [card]=conflicts();
 assert.equal(doc.activeElement,card);
 const selected=button(card,"Inspect Synthetic first appointment");
 assert.ok(selected);
 assert.equal(p.calls.length,2);
 await selected.listeners.click();
 assert.deepEqual(Array.from(p.calls.at(-1).ids),[f.first]);
 await say();
 assert.equal(conflicts().length,0);
 assert.equal(doc.activeElement,p.get("chat-text"));
 const next=button(lastBrief(),"Review fixed overlaps in this briefing");
 await next.listeners.click();
 const replaced=button(conflicts()[0],"Inspect Synthetic first appointment");
 assert.ok(replaced);
 await p.get("open-account-setup").listeners.click();
 assert.equal(conflicts().length,0);
 await p.get("skip-account-setup").listeners.click();
 const beforeSetupClick=p.calls.length;
 await replaced.listeners.click();
 assert.equal(p.calls.length,beforeSetupClick);
 await say();
 firstBrief=lastBrief();
 await button(firstBrief,"Review fixed overlaps in this briefing").listeners.click();
 assert.equal(conflicts().length,1);
 await button(firstBrief,"Refresh briefing when I return after 15 minutes").listeners.click();
 await post({cmd:"review-forget",id:f.second});
 p.run("Date.now=()=>1700000000000;window.dispatchEvent({type:'blur'});Date.now=()=>1700000901000;");
 await p.run("window.onFocus()");
 for(let i=0;i<150&&p.run("chatBusy");i++)await new Promise(resolve=>setTimeout(resolve,5));
 const updated=chat.children.find(n=>n.textContent.startsWith("Updated daily briefing"));
 assert.ok(updated);
 assert.ok(!button(updated,"Review fixed overlaps in this briefing"));
 const before=p.calls.length;
 await selected.listeners.click();await open.listeners.click();
 assert.equal(p.calls.length,before);
 assert.equal(conflicts().length,0);
 process.stdout.write(JSON.stringify({calls:p.calls}));
""")
        self.assertEqual(row["calls"], [{"cmd": "model-status"}, {"cmd": "local-day-briefing"},
                                       {"cmd": "review-read", "ids": [first]}, {"cmd": "local-day-briefing"},
                                       {"cmd": "local-day-briefing"}, {"cmd": "local-day-briefing"}])
        self.assertFalse(fixture.predictor.requests)
        self.assertFalse(broker.effects())

    def test_manual_conflicts_refuses_inconsistent_local_overlap_claims(self):
        from datetime import datetime, timezone
        from evidence.run_reviewed_next_step_http import admit
        from tests.test_local_work_exclusion_peer import HTTPTests

        fixture = HTTPTests()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        fixture.server.agent.clock = lambda: datetime(2031, 7, 15, 14, tzinfo=timezone.utc)
        broker = fixture.server.broker
        fixed = dict(role="fixed-event", earliest=None, deadline=None, minutes=None, work_key=None)
        first = admit(broker, "first-fixed", title="Synthetic first class", **fixed,
                      start="2031-07-15T15:00:00Z", end="2031-07-15T16:00:00Z")
        second = admit(broker, "second-fixed", title="Synthetic second class", **fixed,
                       start="2031-07-15T15:30:00Z", end="2031-07-15T16:30:00Z")
        past = admit(broker, "past-fixed", title="Synthetic out-of-window class", **fixed,
                     start="2031-07-14T15:30:00Z", end="2031-07-14T16:30:00Z")
        admit(broker, "past-fixed-two", title="Synthetic out-of-window event", **fixed,
              start="2031-07-14T15:00:00Z", end="2031-07-14T16:00:00Z")
        payload = dict(first=first, second=second, past=past, token=fixture.server.token,
                       origin=f"http://127.0.0.1:{fixture.server.bound_port}")
        rows = self.run_script("const f="+json.dumps(payload)+";"+r"""
 const rows=[];
 for(const mode of ["exact","duplicate","self","ineligible","truthy","bad-time","disjoint","block-mismatch","omitted","unpaired-block"]){
   const p=await boot(),chat=p.get("chat-transcript");
   p.handlers["reviewed-day-briefing"]=async body=>{
     const response=await fetch(f.origin+"/api",{method:"POST",body:JSON.stringify(body),headers:{
       "Content-Type":"application/json","Origin":f.origin,"Sec-Fetch-Site":"same-origin","X-Imperium-Session":f.token}});
     if(!response.ok)throw Error("HTTP "+response.status);
     const result=await response.json(),data=result.data,proposal=data.proposal;
     const row=data.rows.find(item=>item.id===f.second);
     if(mode==="duplicate")proposal.hard_conflicts.push([f.second,f.first]);
     if(mode==="self")proposal.hard_conflicts=[[f.second,f.second]];
     if(mode==="ineligible")row.normalized.schedule_eligible=false;
     if(mode==="truthy")row.normalized.schedule_eligible="true";
     if(mode==="bad-time")row.normalized.end="not a timestamp";
     if(mode==="disjoint")proposal.hard_conflicts=[[f.second,f.past]];
     if(mode==="block-mismatch")proposal.blocks.find(block=>block.id===f.second).title="Unbound title";
     if(mode==="omitted")proposal.hard_conflicts=proposal.hard_conflicts.filter(ids=>!ids.includes(f.second));
     if(mode==="unpaired-block"){
       proposal.hard_conflicts=proposal.hard_conflicts.filter(ids=>!ids.includes(f.second));
       proposal.blocks.find(block=>block.id===f.second).start="not a timestamp";
     }
     return result;
   };
   p.get("chat-text").value="Show fixed conflicts in my reviewed plan";
   await p.run("sendChat({preventDefault(){}})");
   rows.push({mode,text:chat.textContent,calls:p.calls.map(q=>q.cmd)});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(mode=row["mode"]):
                self.assertEqual(row["calls"], ["model-status", "reviewed-day-briefing"])
                if row["mode"] == "exact":
                    self.assertIn("Synthetic first class", row["text"])
                    self.assertIn("Synthetic second class", row["text"])
                    self.assertNotIn("out-of-window", row["text"])
                else:
                    self.assertIn("fixed overlaps could not be confirmed", row["text"])
                    self.assertNotIn("No fixed overlaps", row["text"])
                    self.assertNotIn("Inspect Synthetic", row["text"])
        self.assertFalse(broker.effects())
        self.assertFalse(fixture.predictor.requests)

    def test_manual_fixed_conflicts_pages_existing_local_results_without_rereading(self):
        from datetime import datetime, timezone
        from unittest.mock import patch
        from uuid import UUID
        from evidence.run_reviewed_next_step_http import admit
        from tests.test_local_work_exclusion_peer import HTTPTests

        fixture = HTTPTests()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        fixture.server.agent.clock = lambda: datetime(2031, 7, 15, 14, tzinfo=timezone.utc)
        broker = fixture.server.broker
        fixed = dict(role="fixed-event", earliest=None, deadline=None, minutes=None, work_key=None)
        ids = {}
        for hour in range(15, 22):
            for index, start in enumerate((0, 10), 1):
                title = f"Synthetic event {hour}-{index}"
                with patch("evidence.run_reviewed_next_step_http.uuid4", return_value=UUID(int=(22-hour)*2+index)):
                    ids[title] = admit(broker, f"fixed-{hour}-{index}", title=title, **fixed,
                                       start=f"2031-07-15T{hour:02d}:{start:02d}:00Z",
                                       end=f"2031-07-15T{hour:02d}:30:00Z")
        payload = dict(ids=ids, token=fixture.server.token,
                       origin=f"http://127.0.0.1:{fixture.server.bound_port}")
        row = self.run_script("const f="+json.dumps(payload)+";"+r"""
 const assert=require("node:assert/strict");
 const p=await boot(),chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
 const doc=p.run("document");
 El.prototype.focus=function(){doc.activeElement=this;};
 const post=async body=>{
   const response=await fetch(f.origin+"/api",{method:"POST",body:JSON.stringify(body),headers:{
     "Content-Type":"application/json","Origin":f.origin,"Sec-Fetch-Site":"same-origin","X-Imperium-Session":f.token}});
   if(!response.ok)throw Error("HTTP "+response.status);
   return response.json();
 };
 p.handlers["reviewed-day-briefing"]=post;
 p.handlers["reviewed-plan-on-date"]=post;
 p.handlers["review-read"]=post;
 const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
 const find=(root,label)=>walk(root).find(n=>n._text.startsWith(label)&&n.listeners.click&&!n.disabled);
 const inspect=root=>walk(root).filter(n=>n._text.startsWith("Inspect ")&&n.listeners.click);
 await say("Show fixed conflicts in my reviewed plan");
 const result=chat.children.find(n=>n.textContent.startsWith("Fixed scheduling conflicts"));
 assert.deepEqual(inspect(result).map(n=>n._text),[15,16,17].flatMap(hour=>[1,2].map(index=>"Inspect Synthetic event "+hour+"-"+index)));
 const more=find(result,"Show 3 more conflicts");
 assert.ok(more);
 const noRead=p.calls.length;
 more.focus();await more.listeners.click();
 assert.notEqual(doc.activeElement,more);
 assert.match(doc.activeElement._text,/Overlaps 4–6 of 7/);
 assert.equal(walk(result).find(n=>n.className==="bubble"&&n._text.includes("Synthetic event 18"))._text.split("\n").length,3);
 assert.equal(inspect(result).length,12);
 await more.listeners.click();
 assert.equal(inspect(result).length,12);
 const last=find(result,"Show 1 more conflict");
 assert.ok(last);
 last.focus();await last.listeners.click();
 assert.equal(doc.activeElement._text,"Overlap 7 of 7");
 assert.equal(inspect(result).length,14);
 assert.ok(!find(result,"Show 1 more conflict"));
 assert.equal(p.calls.length,noRead);
 const lastInspect=inspect(result).at(-1);
 assert.equal(lastInspect._text,"Inspect Synthetic event 21-2");
 await lastInspect.listeners.click();
 assert.deepEqual(Array.from(p.calls.at(-1).ids),[f.ids[lastInspect._text.slice("Inspect ".length)]]);
 await say("Show fixed conflicts in my reviewed plan on 2031-07-15 in UTC");
 const stale=p.calls.length;
 await more.listeners.click();await lastInspect.listeners.click();
 assert.equal(p.calls.length,stale);
 const dated=chat.children.find(n=>n.textContent.startsWith("Fixed scheduling conflicts · 2031-07-15"));
 const datedMore=find(dated,"Show 3 more conflicts");
 assert.ok(datedMore);
 await p.get("open-account-setup").listeners.click();
 await p.get("skip-account-setup").listeners.click();
 await datedMore.listeners.click();
 assert.equal(inspect(dated).length,6);
 assert.equal(p.calls.length,stale);
 process.stdout.write(JSON.stringify({commands:p.calls.map(q=>q.cmd)}));
""")
        self.assertEqual(row["commands"], ["model-status", "reviewed-day-briefing",
                                           "review-read", "reviewed-plan-on-date"])
        self.assertFalse(broker.effects())
        self.assertFalse(fixture.predictor.requests)

    def test_dismissed_proactive_conflict_cannot_publish_an_inflight_inspection(self):
        from datetime import datetime, timezone
        from evidence.run_reviewed_next_step_http import admit
        from tests.test_local_work_exclusion_peer import HTTPTests

        fixture = HTTPTests()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        fixture.server.agent.clock = lambda: datetime(2031, 7, 15, 14, tzinfo=timezone.utc)
        broker = fixture.server.broker
        fixed = dict(role="fixed-event", earliest=None, deadline=None, minutes=None, work_key=None)
        first = admit(broker, "dismiss-first", title="Synthetic first class", **fixed,
                      start="2031-07-15T15:00:00Z", end="2031-07-15T16:00:00Z")
        status, initial = fixture.post({"cmd": "local-day-briefing"})
        self.assertEqual(status, 200)
        admit(broker, "dismiss-second", title="Synthetic second class", **fixed,
              start="2031-07-15T15:30:00Z", end="2031-07-15T16:30:00Z")
        payload = dict(first=first, initial=initial, token=fixture.server.token,
                       origin=f"http://127.0.0.1:{fixture.server.bound_port}")
        rows = self.run_script("const f="+json.dumps(payload)+";"+r"""
 const assert=require("node:assert/strict"),rows=[];
 for(const mode of ["read-pending","opted-out"]){
 const p=await boot(),chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
 const opened=deferred(), release=deferred();
 let reads=0;
 const post=async body=>{
   const response=await fetch(f.origin+"/api",{method:"POST",body:JSON.stringify(body),headers:{
     "Content-Type":"application/json","Origin":f.origin,"Sec-Fetch-Site":"same-origin","X-Imperium-Session":f.token}});
   if(!response.ok)throw Error("HTTP "+response.status);
   return response.json();
 };
 p.handlers["local-day-briefing"]=q=>++reads===1?f.initial:post(q);
 p.handlers["review-read"]=async q=>{
    const payload=await post(q);
    opened.resolve();
    await release.promise;
    return payload;
 };
 const button=(root,label)=>walk(root).find(n=>n._text===label&&n.listeners.click);
 p.get("chat-text").value="Show my daily briefing";
 await p.run("sendChat({preventDefault(){}})");
 const refresh=button(chat,"Refresh briefing when I return after 15 minutes");
 await refresh.listeners.click();
 p.run("Date.now=()=>1700000000000;window.dispatchEvent({type:'blur'});Date.now=()=>1700000901000;");
 await p.run("window.onFocus()");
 for(let n=0;n<180&&p.run("chatBusy");n++)await new Promise(resolve=>setTimeout(resolve,5));
 const notice=chat.children.find(n=>n.textContent.startsWith("New scheduling conflict"));
 const dismiss=button(notice,"Dismiss conflict notice");
 const inspect=button(notice,"Inspect Synthetic first class");
 const doc=p.run("document");
 El.prototype.focus=function(){doc.activeElement=this;};
 let pending;
 if(mode==="read-pending"){
   pending=inspect.listeners.click();
   await opened.promise;
 }else await refresh.listeners.click();
 dismiss.focus();
 await dismiss.listeners.click();
 assert.ok(!chat.children.includes(notice));
 assert.equal(doc.activeElement,p.get("chat-text"));
 if(pending){release.resolve();await pending;}
 await inspect.listeners.click();
 assert.doesNotMatch(chat.textContent,/Reviewed planning inputs in this local store/);
 rows.push({mode,calls:p.calls});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(mode=row["mode"]):
                expected = [{"cmd": "model-status"}, {"cmd": "local-day-briefing"}, {"cmd": "local-day-briefing"}]
                if row["mode"] == "read-pending":
                    expected.append({"cmd": "review-read", "ids": [first]})
                self.assertEqual(row["calls"], expected)
        self.assertFalse(broker.effects())
        self.assertFalse(fixture.predictor.requests)

    def test_briefing_conflict_reviews_offer_exact_current_items(self):
        from datetime import datetime, timezone
        from uuid import uuid4
        from imperium.reviewed_obligations import ReviewedObligations
        from tests.test_local_work_exclusion_peer import HUMAN, HTTPTests

        fixture = HTTPTests()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        fixture.server.agent.clock = lambda: datetime(2031, 7, 15, 14, tzinfo=timezone.utc)
        broker = fixture.server.broker

        def admit(name, title, start, end):
            broker.grant(name, "source-fixture")
            quote = "Reviewed synthetic commitment."
            broker.register_source("fixture:" + name, quote.encode(), "v1", name)
            source = broker.source_snapshot("fixture:" + name)
            citation = dict(source_id=source.source_id, revision=source.revision, sha256=source.sha256,
                            grant_generation=source.generation, start=0, end=len(source.content),
                            offset_basis="utf8-bytes")
            row = str(uuid4())
            ReviewedObligations(broker).admit(row, citation, quote, dict(
                HUMAN, role="fixed-event", title=title, start=start, end=end,
                earliest=None, deadline=None, minutes=None, work_key=None))
            return row

        first = admit("initial-fixed", "Synthetic first commitment", "2031-07-15T15:00:00Z", "2031-07-15T16:00:00Z")
        status, initial = fixture.post({"cmd": "local-day-briefing"})
        self.assertEqual(status, 200)
        self.assertEqual(initial["data"]["proposal"]["hard_conflicts"], [])
        second = admit("new-fixed", "Synthetic second commitment", "2031-07-15T15:30:00Z", "2031-07-15T16:30:00Z")
        payload = dict(first=first, second=second, initial=initial, token=fixture.server.token,
                       origin=f"http://127.0.0.1:{fixture.server.bound_port}")
        result = self.run_script("const fixture="+json.dumps(payload)+";"+r"""
 const assert=require("node:assert/strict");
 const p=await boot(),chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
 const post=async body=>{
   const response=await fetch(fixture.origin+"/api",{method:"POST",body:JSON.stringify(body),headers:{
     "Content-Type":"application/json","Origin":fixture.origin,"Sec-Fetch-Site":"same-origin",
     "X-Imperium-Session":fixture.token}});
   if(!response.ok)throw Error("HTTP "+response.status);
   return response.json();
 };
 let reads=0,time=1700000000000;
 p.handlers["local-day-briefing"]=q=>++reads===1?fixture.initial:post(q);
 p.handlers["review-read"]=post;
 p.handlers["reviewed-day-briefing"]=post;
 p.handlers["reviewed-plan-on-date"]=post;
 const comeBack=async()=>{
   p.run("Date.now=()=>"+time);
   p.run("window.dispatchEvent({type:'blur'})");
   time+=901000;p.run("Date.now=()=>"+time);
   await p.run("window.onFocus()");
   for(let i=0;i<150&&p.run("chatBusy");i++)await new Promise(resolve=>setTimeout(resolve,5));
 };
 p.get("chat-text").value="Show my daily briefing";
 await p.run("sendChat({preventDefault(){}})");
 const button=(root,label)=>walk(root).find(n=>n._text===label&&n.listeners.click);
 await button(chat,"Refresh briefing when I return after 15 minutes").listeners.click();
 await comeBack();
 const notice=chat.children.find(n=>n.textContent.startsWith("New scheduling conflict"));
 assert.ok(notice);
 const format=value=>new Intl.DateTimeFormat(undefined,{year:"numeric",month:"short",day:"numeric",hour:"numeric",minute:"2-digit",second:"2-digit",timeZoneName:"shortOffset"}).format(new Date(value));
 assert.ok(notice.textContent.includes("Overlap from "+format("2031-07-15T15:30:00Z")+" to "+
   format("2031-07-15T16:00:00Z")));
 const first=button(notice,"Inspect Synthetic first commitment");
 const second=button(notice,"Inspect Synthetic second commitment");
 assert.ok(first&&second);
 assert.ok(!p.calls.some(q=>q.cmd==="review-read"));
 await first.listeners.click();
 assert.match(chat.textContent,/Reviewed planning inputs in this local store/);
 const askConflicts=async()=>{
   p.get("chat-text").value="Show fixed scheduling conflicts in my reviewed plan";
   await p.run("sendChat({preventDefault(){}})");
 };
 p.run('planningDraft={id:"unsaved-synthetic-review",version:3};');
 await askConflicts();
 assert.equal(p.run("planningDraft.id"),"unsaved-synthetic-review");
 assert.match(chat.textContent,/review still in progress has not been saved and is not part of this conflict check/);
 const manual=chat.children.find(n=>n.textContent.startsWith("Fixed scheduling conflicts"));
 const manualItem=button(manual,"Inspect Synthetic first commitment");
 assert.ok(manualItem);
 p.get("chat-text").value="Show fixed conflicts in my reviewed plan on 2031-07-15 in America/Chicago";
 await p.run("sendChat({preventDefault(){}})");
 const dated=chat.children.find(n=>n.textContent.startsWith("Fixed scheduling conflicts · 2031-07-15"));
 assert.ok(dated?.textContent.includes("America/Chicago"));
 const callsAfterDated=p.calls.length;
 await manualItem.listeners.click();
 assert.equal(p.calls.length,callsAfterDated);
 assert.equal((await post({cmd:"review-forget",id:fixture.second})).retrieval,"excluded");
 await second.listeners.click();
 assert.match(chat.textContent,/This planning item is no longer available/);
 await askConflicts();
 assert.match(chat.textContent,/No fixed overlaps were found in the current reviewed window/);
 const expired=p.calls.length;
 await manualItem.listeners.click();
 assert.equal(p.calls.length,expired);
 const dismiss=button(notice,"Dismiss conflict notice");
 assert.ok(dismiss);
 assert.ok(!button(dated,"Dismiss conflict notice"));
 const doc=p.run("document"),El=p.get("chat-text").constructor;
 El.prototype.focus=function(){doc.activeElement=this;};
 dismiss.focus();
 const beforeDismiss=p.calls.length;
 await dismiss.listeners.click();
 assert.equal(p.calls.length,beforeDismiss);
 assert.equal(p.run("document.activeElement === chatText"),true);
 await first.listeners.click();
 await second.listeners.click();
 assert.equal(p.calls.length,beforeDismiss);
 await comeBack();
 await first.listeners.click();
 await second.listeners.click();
 process.stdout.write(JSON.stringify({calls:p.calls,notices:chat.children.filter(n=>n.textContent.startsWith(
   "New scheduling conflict")).length}));
""")
        self.assertEqual(result["calls"], [
            {"cmd": "model-status"}, {"cmd": "local-day-briefing"}, {"cmd": "local-day-briefing"},
            {"cmd": "review-read", "ids": [first]}, {"cmd": "reviewed-day-briefing"},
            {"cmd": "reviewed-plan-on-date", "day": "2031-07-15", "zone": "America/Chicago"},
            {"cmd": "review-read", "ids": [second]}, {"cmd": "reviewed-day-briefing"},
            {"cmd": "local-day-briefing"},
        ])
        self.assertEqual(result["notices"], 0)
        self.assertFalse(broker.effects())
        self.assertFalse(fixture.predictor.requests)

    def test_manual_briefing_discards_response_after_account_setup_changes(self):
        row = self.run_script(r"""
 const p=await boot();
 const pending=deferred(), started=deferred();
 const plan={status:"answered",tool:"day.reviewed",authority:"read-only-tools",
   reply:"Synthetic briefing result",effects:[],data:{effects:[]}};
 p.handlers["local-day-briefing"]=()=>{started.resolve();return pending.promise;};
 const request=()=>{
   p.get("chat-text").value="Show my daily briefing";
   return p.run("sendChat({preventDefault(){}})");
 };
 const opening=request();
 await started.promise;
 await p.get("open-account-setup").listeners.click();
 await p.get("skip-account-setup").listeners.click();
 pending.resolve(plan);
 await opening;
 const late=p.get("chat-transcript").textContent;
 p.handlers["local-day-briefing"]=()=>plan;
 await request();
 process.stdout.write(JSON.stringify({late,fresh:p.get("chat-transcript").textContent,
   busy:p.run("chatBusy"),calls:p.calls.map(q=>q.cmd)}));
""")
        self.assertNotIn('Synthetic briefing result', row['late'])
        self.assertIn('Synthetic briefing result', row['fresh'])
        self.assertFalse(row['busy'])
        self.assertEqual(row['calls'], ['model-status', 'local-day-briefing', 'local-day-briefing'])

    def test_manual_briefing_rejects_missing_or_nonempty_effects(self):
        rows = self.run_script(r"""
 const rows=[];
 for (const mode of ["current","top","data","missing-top","missing-data"]) {
   const p=await boot();
   const plan={status:"answered",tool:"day.reviewed",authority:"read-only-tools",
     reply:"Synthetic briefing content",effects:[],data:{effects:[]}};
   if(mode==="top")plan.effects=["unexpected"];
   if(mode==="data")plan.data.effects=["unexpected"];
   if(mode==="missing-top")delete plan.effects;
   if(mode==="missing-data")delete plan.data.effects;
   p.handlers["local-day-briefing"]=()=>plan;
   p.get("chat-text").value="What happened overnight?";
   await p.run("sendChat({preventDefault(){}})");
   rows.push({mode,text:p.get("chat-transcript").textContent,calls:p.calls.map(q=>q.cmd)});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(mode=row['mode']):
                self.assertEqual(row['calls'], ['model-status', 'local-day-briefing'])
                self.assertEqual('Synthetic briefing content' in row['text'], row['mode'] == 'current')
                if row['mode'] != 'current':
                    self.assertIn('A current reviewed plan was not available.', row['text'])

    def test_reviewed_followup_actions_expire_on_account_setup_change(self):
        rows = self.run_script(r"""
 const rows=[];
 for (const action of ["set","remove","resolve"]) {
   const p=await boot();
   const id="11111111-1111-4111-8111-111111111111";
   const row={id,standing:"human-admitted-planning",quote:"Reply expected",
     human:{title:"Synthetic follow-up",role:"response-awaited",state:"open",applicability:"applicable"},
     normalized:{schedule_eligible:false,ineligible_reasons:[]},
     citation:{sha256:"a".repeat(64),grant_generation:9},
     response_store_epoch:"22222222-2222-4222-8222-222222222222",
     followup_reminder:{day:"2000-01-01",zone:"America/Chicago"}};
   p.handlers["review-inspect"]=()=>({items:[{id,forgotten:0}]});
   p.handlers["review-read"]=()=>({authority:"proposal-only",rows:[row],omitted:[]});
   const commands={set:"review-followup-set",remove:"review-followup-remove",resolve:"review-response-resolve"};
   const labels={set:"Set follow-up reminder",remove:"Remove follow-up reminder",resolve:"Confirm resolved"};
   const walk=n=>[n,...n.children.flatMap(walk)];
   const say=async()=>{
     p.get("chat-text").value="Show reviewed planning";
     await p.run("sendChat({preventDefault(){}})");
   };
   const button=label=>walk(p.get("chat-transcript")).findLast(n=>n._text===label && n.listeners.click);
   await say();
   if(action==="resolve")await button("Mark response resolved").listeners.click();
   const old=button(labels[action]);
   await p.get("open-account-setup").listeners.click();
   await p.get("skip-account-setup").listeners.click();
   await old.listeners.click();
   const before=p.calls.filter(q=>q.cmd===commands[action]).length;
   await say();
   if(action==="resolve")await button("Mark response resolved").listeners.click();
   await button(labels[action]).listeners.click();
   rows.push({action,before,writes:p.calls.filter(q=>q.cmd===commands[action])});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(action=row['action']):
                self.assertEqual(row['before'], 0)
                self.assertEqual(len(row['writes']), 1)
                self.assertEqual(row['writes'][0]['generation'], 9)
                self.assertIs(row['writes'][0]['human_confirmed'], True)

    def test_canvas_reminder_request_offers_local_review_without_saving(self):
        rows = self.run_script(r"""
 const assert=require("node:assert/strict"),rows=[],origin="https://school.example.test";
 for(const mode of ["current","replacement","setup","clear","canvas-change","no-native"]){
   const native=[];
   const p=await boot(mode==="no-native"?undefined:{messageHandlers:{canvasAssignment:{postMessage(q){
     native.push(q);
     if(q.canvas_action==="saved-assignments")return {profile:"canvas-saved-assignments-v1",origin,next_ticket:null,items:[]};
     return null;
   }}}},mode==="no-native"?"":"canvas");
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const current=()=>walk(chat).findLast(n=>n._text==="Review saved Canvas assignments"&&n.listeners.click);
   await say("Remind me about Canvas assignment 11 tomorrow.");
   assert.match(chat.textContent,/No reminder was scheduled/);
   assert.deepEqual(native.filter(q=>!q.cancel),[]);
   const first=current();
   assert.equal(!!first,mode!=="no-native");
   if(mode==="replacement")await say("Remind me about Canvas assignment 12 tomorrow.");
   if(mode==="setup"){
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
   }
   if(mode==="clear")await p.run("clearChat()");
   if(mode==="canvas-change")p.run('window.dispatchEvent({type:"imperium-canvas-connection-changed"})');
   if(first)await first.listeners.click();
   if(mode==="replacement"){
     assert.deepEqual(native.filter(q=>!q.cancel),[]);
     await current().listeners.click();
   }
   rows.push({mode,native:native.filter(q=>!q.cancel),local:p.calls.map(q=>q.cmd),text:chat.textContent});
 }
 process.stdout.write(JSON.stringify(rows));
""", canvas_origin="https://school.example.test")
        for row in rows:
            with self.subTest(mode=row["mode"]):
                opened = row["mode"] in ("current", "replacement")
                self.assertEqual(row["native"], [{"canvas_action": "saved-assignments"}] if opened else [])
                self.assertEqual("There are no saved assignments" in row["text"], opened)
                self.assertTrue(set(row["local"]) <= {"model-status", "chat-clear"})

    def test_direct_canvas_reminders_are_local_scoped_and_fail_closed(self):
        rows = self.run_script(r"""
 const assert=require("node:assert/strict"),origin="https://school.example.test",rows=[];
 for(const scope of ["due","upcoming"]) for(const mode of ["current","empty","missing","malformed","wide-title","blank-title","nul-title","extra-row","effect","extra","late-setup","late-canvas"]){
   const native=[],entered=deferred(),release=deferred();
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     native.push(q);
     return {profile:"canvas-saved-assignments-v1",origin,next_ticket:null,items:[]};
   }}}},"canvas");
   const command="canvas-"+scope+"-reminders";
   const plan={status:command,effects:[],canvas_reminders:[{title:"Synthetic due Canvas assignment",day:"2031-07-15",zone:"UTC"}]};
   if(mode==="empty")plan.canvas_reminders=[];
   if(mode==="missing")delete plan.canvas_reminders;
   if(mode==="malformed")plan.canvas_reminders[0].zone="unlisted";
   if(mode==="wide-title")plan.canvas_reminders[0].title+="é".repeat(128);
   if(mode==="blank-title")plan.canvas_reminders[0].title="  ";
   if(mode==="nul-title")plan.canvas_reminders[0].title+="\0";
   if(mode==="extra-row")plan.canvas_reminders[0].account="unexpected@example.test";
   if(mode==="effect")plan.effects=["unexpected"];
   if(mode==="extra")plan.reply="Other local planning data";
   p.handlers[command]=async()=>{
     if(mode.startsWith("late-")){entered.resolve();await release.promise;}
     return plan;
   };
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   p.get("chat-text").value=mode==="empty"?"What Canvas reminders are "+scope+"?":"Show my "+scope+" Canvas assignment reminders.";
   const pending=p.run("sendChat({preventDefault(){}})");
   if(mode.startsWith("late-")){
     await Promise.race([entered.promise,pending.then(()=>assert.fail("Local Canvas reminder read did not start"))]);
     if(mode==="late-setup")await p.get("open-account-setup").listeners.click();
     else p.run('window.dispatchEvent({type:"imperium-canvas-connection-changed"})');
     release.resolve();
   }
   await pending;
   const before=native.length;
   await walk(chat).find(n=>n._text==="Review saved Canvas assignments"&&n.listeners.click)?.listeners.click();
   rows.push({mode,scope,text:chat.textContent,before,native:native.filter(q=>!q.cancel),local:p.calls.map(q=>q.cmd)});
 }
 process.stdout.write(JSON.stringify(rows));
""",canvas_origin="https://school.example.test")
        for row in rows:
            with self.subTest(mode=row["mode"], scope=row["scope"]):
                mode = row["mode"]
                self.assertEqual(row["before"], 0)
                self.assertEqual(row["local"], ["model-status", "canvas-" + row["scope"] + "-reminders"])
                self.assertEqual(row["native"], [{"canvas_action":"saved-assignments"}] if mode == "current" else [])
                self.assertEqual("Synthetic due Canvas assignment" in row["text"], mode == "current")
                self.assertNotIn("Other local planning data", row["text"])
                if mode == "current":
                    label = "Upcoming Canvas reminders" if row["scope"] == "upcoming" else "Canvas reminders due"
                    self.assertIn(label + " (1)", row["text"])
                if mode == "empty":
                    self.assertIn("No " + row["scope"] + " Canvas reminders", row["text"])
                if mode in ("missing","malformed","wide-title","blank-title","nul-title","extra-row","effect","extra"):
                    self.assertIn("Canvas reminders could not be confirmed",row["text"])

    def test_due_canvas_reminder_opens_saved_assignments_only_from_current_briefing(self):
        rows = self.run_script(r"""
 const rows=[],origin="https://school.example.test";
 for(const mode of ["current","replacement","setup","clear","canvas-change","no-native"]){
   const native=[];
   const p=await boot(mode==="no-native"?undefined:{messageHandlers:{canvasAssignment:{postMessage(q){
     native.push(q);
     if(q.canvas_action==="saved-assignments")return {profile:"canvas-saved-assignments-v1",origin,next_ticket:null,items:[{
       ticket:"a".repeat(32),course_id:"82",assignment_id:"11",title:"Synthetic saved assignment",
       due_state:"value",due_at:"2031-07-16T14:00:00Z",planning_reviewed:false,planning_summary:null}]};
     return null;
   }}}},mode==="no-native"?"":"canvas");
   const result={status:"answered",tool:"day.reviewed",authority:"read-only-tools",reply:"Synthetic reviewed plan",effects:[],
     data:{coverage:"no reviewed rows selected",effects:[]},canvas_reminders:[
       {title:"Synthetic saved assignment",day:"2031-07-15",zone:"America/Chicago"}]};
   p.handlers["local-day-briefing"]=()=>result;
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const say=async()=>{
     p.get("chat-text").value="Show my daily briefing";
     await p.run("sendChat({preventDefault(){}})");
   };
   await say();
   const notice=chat.children.find(n=>n.textContent.includes("Canvas reminders due"));
   const button=walk(notice).find(n=>n._text==="Review saved Canvas assignments"&&n.listeners.click);
   const before=native.length;
   if(mode==="replacement")await say();
   if(mode==="setup"){
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
   }
   if(mode==="clear")await p.run("clearChat()");
   if(mode==="canvas-change")p.run('window.dispatchEvent({type:"imperium-canvas-connection-changed"})');
   if(button)await button.listeners.click();
   rows.push({mode,offered:!!button,before,native:native.filter(q=>!q.cancel),
     local:p.calls.map(q=>q.cmd),text:chat.textContent});
 }
 process.stdout.write(JSON.stringify(rows));
""", canvas_origin="https://school.example.test")
        for row in rows:
            with self.subTest(mode=row["mode"]):
                self.assertEqual(row["before"], 0)
                self.assertEqual(row["offered"], row["mode"] != "no-native")
                self.assertEqual(row["native"], [{"canvas_action": "saved-assignments"}] if row["mode"] == "current" else [])
                self.assertEqual("Review assignments saved on this Mac" in row["text"], row["mode"] == "current")
                self.assertTrue(set(row["local"]) <= {"model-status", "local-day-briefing", "chat-clear"})

    def test_ambiguous_assignment_reminder_requires_a_named_source(self):
        row = self.run_script(r"""
 const native=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){native.push(q);}}}},"canvas");
 const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
 for(const text of ["Set a reminder for the assignment in Gmail.","Remind me about assignment 11 tomorrow.",
     "Remind me about the Canvas assignment mentioned in Gmail."]){
     p.get("chat-text").value=text;
     await p.run("sendChat({preventDefault(){}})");
 }
 process.stdout.write(JSON.stringify({native,commands:p.calls.map(q=>q.cmd),text:chat.textContent,
     options:walk(chat).filter(n=>n._text==="Review saved Canvas assignments").length}));
""")
        self.assertEqual(row["native"], [])
        self.assertEqual(row["commands"], ["model-status"])
        self.assertEqual(row["options"], 0)
        self.assertEqual(row["text"].count("Name the reviewed source"), 3)

    def test_canvas_reminder_keeps_exact_request_across_explicit_saved_pages(self):
        rows = self.run_script(r"""
 const assert=require("node:assert/strict"), rows=[], origin="https://school.example.test";
 for(const mode of ["later","duplicate","course","earlier","stale","late-setup","late-clear","wrong-scope","scope-duplicate"]){
   const calls=[],opened=deferred(),release=deferred();
   const item=(ticket,course,id)=>({ticket:ticket.repeat(32),course_id:course,assignment_id:id,
     title:"Synthetic course "+course,due_state:"value",due_at:"2031-07-17T15:00:00Z",
     planning_reviewed:false,planning_summary:null});
   const first=item("a","82",["later","stale"].includes(mode)?"12":"11");
   const last=item("b","83",mode==="earlier"?"13":"11");
   const p=await boot({messageHandlers:{canvasAssignment:{async postMessage(q){
     calls.push(q);
     if(mode==="scope-duplicate")return {profile:"canvas-saved-assignments-v1",origin,
       items:[q.saved_next_ticket?last:item("a","83","11")],next_ticket:q.saved_next_ticket?null:"d".repeat(32)};
     if(q.course_id) return {profile:"canvas-saved-assignments-v1",origin,items:[mode==="course"?last:first],next_ticket:null};
     const later=Boolean(q.saved_next_ticket);
     if(later&&mode.startsWith("late-")){opened.resolve();await release.promise;}
     return {profile:"canvas-saved-assignments-v1",origin,items:[later?last:first],
       next_ticket:later?null:"d".repeat(32)};
   }}}},"canvas");
   p.run('Date=class extends Date {constructor(...args){super(...(args.length?args:["2031-07-15T15:00:00Z"]));} static now(){return Date.parse("2031-07-15T15:00:00Z");}}');
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   const button=label=>walk(chat).findLast(n=>n.listeners.click&&n._text===label);
   await say("Remind me about Canvas assignment 11"+(["course","wrong-scope","scope-duplicate"].includes(mode)?" in course 83":"")+" tomorrow in America/Chicago.");
   await button("Review saved Canvas assignments").listeners.click();
   assert.equal(calls.length,1);
   if(!["course","wrong-scope"].includes(mode))assert.equal(walk(chat).find(n=>n.type==="date").value,"");
   const next=button("Show older saved assignments");
   if(mode==="stale")await say("Remind me about Canvas assignment 12 tomorrow in America/Chicago.");
   const opening=next?.listeners.click();
   if(mode.startsWith("late-")){
     await opened.promise;
     if(mode==="late-clear")await p.run("clearChat()");
     else await p.get("open-account-setup").listeners.click();
     release.resolve();
   }
   await opening;
   const value=walk(chat).filter(n=>n.type==="date").at(-1)?.value ?? "";
   rows.push({mode,value,calls,text:chat.textContent,local:p.calls.map(q=>q.cmd)});
 }
 process.stdout.write(JSON.stringify(rows));
""", canvas_origin="https://school.example.test")
        for row in rows:
            with self.subTest(mode=row["mode"]):
                mode = row["mode"]
                self.assertEqual(row["value"], "2031-07-16" if mode in ("later", "course") else "")
                request = {"canvas_action": "saved-assignments"}
                if mode in ("course", "wrong-scope", "scope-duplicate"):
                    request.update(course_id="83", assignment_id="11")
                self.assertEqual(row["calls"], [request] +
                                 ([] if mode in ("stale", "course", "wrong-scope") else [{"saved_next_ticket": "d"*32}]) +
                                 ([{"cancel": True}] if mode == "late-clear" else []))
                self.assertEqual(row["local"], ["model-status", "chat-clear"] if mode == "late-clear" else ["model-status"])
                if mode.startswith("late-"):
                    self.assertNotIn("Synthetic course 83", row["text"])
                if mode == "wrong-scope":
                    self.assertNotIn("Synthetic course 82", row["text"])
                if mode == "earlier":
                    self.assertIn("A matching assignment was on an earlier page.", row["text"])
                if mode in ("duplicate", "scope-duplicate"):
                    self.assertIn("More than one saved assignment matched.", row["text"])

    def test_typed_canvas_reminder_prefills_only_a_current_exact_saved_assignment(self):
        rows = self.run_script(r"""
 const assert=require("node:assert/strict"),rows=[],origin="https://school.example.test";
 for(const mode of ["exact","missing","ambiguous","expired","later-write","course-match","paged","transcript","invalid-edit","expired-after-open"]){
   const calls=[];
   const assignment=(ticket,course,id)=>({ticket:ticket.repeat(32),course_id:course,assignment_id:id,
     title:"Synthetic course "+course,due_state:"value",due_at:"2031-07-17T15:00:00Z",
     planning_reviewed:false,planning_summary:null});
   const first=assignment("a","82",mode==="missing"?"13":"11");
   const second=assignment("b","83",["ambiguous","course-match"].includes(mode)?"11":"12");
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(q.canvas_action==="saved-assignments")return {profile:"canvas-saved-assignments-v1",origin,
       next_ticket:mode==="paged"?"d".repeat(32):null,items:q.course_id?[second]:[first,second]};
     return {profile:"canvas-saved-assignment-reminder-v1",ticket:q.saved_assignment_ticket,
       action:q.saved_action,reminder:{day:q.day,zone:q.zone}};
   }}}},"canvas");
   p.run('Date=class extends Date {constructor(...args){super(...(args.length?args:["2031-07-15T15:00:00Z"]));} static now(){return Date.parse("2031-07-15T15:00:00Z");}}');
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   const date=mode==="expired"?"on 2031-07-19":"tomorrow";
   const wording=mode==="course-match" ? "Set a reminder for Canvas assignment 11 in course 83 on 2031-07-16 in America/Chicago."
     : "Remind me about Canvas assignment 11 "+date+" in America/Chicago.";
   if(mode==="transcript"){
     const id="00000000-0000-4000-8000-000000000027";
     p.get("asr-file").files=[{name:"synthetic.wav",size:100,arrayBuffer:async()=>new Uint8Array(100).buffer}];
     p.handlers["asr-prepare"]=()=>({status:"asr-prepared",id,epoch:7});
     p.handlers["audio-binary"]=()=>({status:"asr-transcript",id,epoch:7,text:wording});
     p.run("chooseASR()");await p.run("confirmASR()");
     assert.equal(calls.length,0);
     assert.equal(p.get("chat-text").value,wording);
     assert.doesNotMatch(chat.textContent,/No reminder was scheduled/);
     await p.run("sendChat({preventDefault(){}})");
   }else await say(wording);
   const button=label=>walk(chat).find(n=>n.listeners.click&&n._text===label);
   assert.equal(calls.length,0);
   await button("Review saved Canvas assignments").listeners.click();
   assert.equal(calls.length,1);
   const dates=walk(chat).filter(n=>n.type==="date");
   const values=dates.map(n=>n.value);
   if(mode==="invalid-edit")dates[0].value="2031-07-19";
   if(mode==="expired-after-open"){
     p.run('Date=class extends Date {constructor(...args){super(...(args.length?args:["2031-07-18T15:00:00Z"]));} static now(){return Date.parse("2031-07-18T15:00:00Z");}}');
   }
   const saves=walk(chat).filter(n=>n.listeners.click&&n._text==="Review saving local reminder");
   if(mode==="later-write")await say("Remind me about Canvas assignment 12 tomorrow in America/Chicago.");
   if(["exact","later-write","course-match","transcript","invalid-edit","expired-after-open"].includes(mode))await saves[0].listeners.click();
   rows.push({mode,values,calls,local:p.calls.map(q=>q.cmd),text:chat.textContent});
 }
 process.stdout.write(JSON.stringify(rows));
""", canvas_origin="https://school.example.test", synthetic_audio=True)
        for row in rows:
            with self.subTest(mode=row["mode"]):
                mode = row["mode"]
                expected_days = ["2031-07-16"] if mode == "course-match" else (
                    ["2031-07-16", ""] if mode in ("exact", "later-write", "transcript", "invalid-edit", "expired-after-open") else ["", ""])
                self.assertEqual(row["values"], expected_days)
                feedback = {
                    "missing": "No saved assignment matched the request.",
                    "ambiguous": "More than one saved assignment matched.",
                    "paged": "The saved list has more pages.",
                    "expired": "The requested date is outside the reminder window.",
                    "invalid-edit": "Choose a date from today through the saved Canvas deadline.",
                    "expired-after-open": "The saved Canvas reminder window is no longer available.",
                }
                if mode in feedback:
                    self.assertIn(feedback[mode], row["text"])
                request = {"canvas_action": "saved-assignments"}
                if mode == "course-match":
                    request.update(course_id="83", assignment_id="11")
                expected = [request]
                if mode in ("exact", "course-match", "transcript"):
                    ticket = ("b" if mode == "course-match" else "a")*32
                    expected.append({"saved_assignment_ticket": ticket, "saved_action": "reminder-save",
                                     "day": "2031-07-16", "zone": "America/Chicago"})
                self.assertEqual(row["calls"], expected)
                self.assertEqual("It can appear in your local briefing when due." in row["text"],
                                 mode in ("exact", "course-match", "transcript"))
                expected_local = ["model-status", "asr-prepare", "audio-binary"] if mode == "transcript" else ["model-status"]
                self.assertEqual([cmd for cmd in row["local"] if cmd != "asr-cancel"], expected_local)

    def test_manual_daily_briefing_shows_due_local_followups_once(self):
        from datetime import datetime, timezone
        from evidence.run_reviewed_next_step_http import admit
        from tests.test_local_work_exclusion_peer import HTTPTests

        fixture = HTTPTests()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        fixture.server.agent.clock = lambda: datetime(2031, 7, 15, 4, 30, tzinfo=timezone.utc)
        broker = fixture.server.broker
        identifiers = {}
        for name, title, day, zone in (
            ("due", "Synthetic follow-up due now", "2031-07-15", "UTC"),
            ("later-date", "Synthetic follow-up several days out", "2031-07-17", "UTC"),
            ("not-due", "Synthetic follow-up on a later local day", "2031-07-15", "America/Chicago"),
            ("withdrawn", "Withdrawn synthetic reminder", "2031-07-14", "UTC"),
        ):
            review = admit(broker, name, title=title, role="response-awaited", time_form="unresolved",
                           start=None,end=None,earliest=None,deadline=None,minutes=None,work_key=None)
            identifiers[name] = review
            status, data = fixture.post({"cmd": "review-read", "ids": [review]})
            self.assertEqual(status, 200)
            item, = data["rows"]
            status, _ = fixture.post(dict(cmd="review-followup-set", id=review, day=day, zone=zone,
                human_confirmed=True, source_sha256=item["citation"]["sha256"],
                generation=item["citation"]["grant_generation"], store_epoch=item["response_store_epoch"]))
            self.assertEqual(status, 200)
        broker.revoke("withdrawn")
        payload = dict(due=identifiers["due"],token=fixture.server.token,origin=f"http://127.0.0.1:{fixture.server.bound_port}")
        row = self.run_script("const f="+json.dumps(payload)+";"+r"""
 const assert=require("node:assert/strict"),p=await boot(),chat=p.get("chat-transcript");
 const walk=n=>[n,...n.children.flatMap(walk)];
 p.run('Date=class extends Date {constructor(...args){super(...(args.length?args:["2031-07-15T04:30:00Z"]));}}');
 const post=async q=>{
   const response=await fetch(f.origin+"/api",{method:"POST",body:JSON.stringify(q),headers:{
     "Content-Type":"application/json","Origin":f.origin,"Sec-Fetch-Site":"same-origin","X-Imperium-Session":f.token}});
   if(!response.ok)throw Error("HTTP "+response.status);
   return response.json();
 };
 p.handlers["local-day-briefing"]=p.handlers["review-read"]=p.handlers["review-followup-remove"]=post;
 const say=async()=>{p.get("chat-text").value="Show my daily briefing";await p.run("sendChat({preventDefault(){}})");};
 const notices=()=>chat.children.filter(n=>n.textContent.startsWith("Follow-up reminder"));
 await say();
 assert.equal(notices().length,1);
 const [notice]=notices();
 assert.match(notice.textContent,/Synthetic follow-up due now/);
 assert.doesNotMatch(notice.textContent,/later local day/);
 assert.match(notice.textContent,/No inbox check/);
 assert.ok(walk(notice).some(n=>n._text==="Review this follow-up"&&n.listeners.click));
 await say();
 const toggle=walk(chat).find(n=>n._text==="Refresh briefing when I return after 15 minutes"&&n.listeners.click);
 await toggle.listeners.click();
 p.run("Date.now=()=>1700000000000;window.dispatchEvent({type:'blur'});Date.now=()=>1700000901000;");
 await p.run("window.onFocus()");
 for(let i=0;i<150&&p.run("chatBusy");i++)await new Promise(resolve=>setTimeout(resolve,5));
 assert.equal(notices().length,1);
 const button=(root,label)=>walk(root).find(n=>n._text===label&&n.listeners.click);
 await button(notice,"Dismiss follow-up notice").listeners.click();
 assert.equal(notices().length,0);
 p.get("chat-text").value="What follow-ups are due?";
 await p.run("sendChat({preventDefault(){}})");
 const list=chat.children.find(n=>n.textContent.startsWith("Due local follow-ups"));
 assert.ok(list);
 p.get("chat-text").value="Which follow-ups are coming up?";
 await p.run("sendChat({preventDefault(){}})");
 const upcoming=chat.children.find(n=>n.textContent.startsWith("Upcoming local follow-ups"));
 assert.ok(upcoming);
 assert.match(upcoming.textContent,/later local day/);
 assert.match(upcoming.textContent,/several days out/);
 assert.ok(upcoming.textContent.indexOf("later local day")<upcoming.textContent.indexOf("several days out"));
 assert.doesNotMatch(upcoming.textContent,/due now/);
 p.get("chat-text").value="Show my local follow-up reminders";
 await p.run("sendChat({preventDefault(){}})");
 const all=chat.children.find(n=>n.textContent.startsWith("Local follow-up reminders"));
 assert.ok(all);
 assert.match(all.textContent,/later local day/);
 assert.match(all.textContent,/due now/);
 assert.match(all.textContent,/Some reviewed inputs are unavailable/);
 assert.doesNotMatch(all.textContent,/Withdrawn synthetic reminder/);
 assert.match(list.textContent,/Synthetic follow-up due now/);
 assert.doesNotMatch(list.textContent,/later local day/);
 assert.ok(!p.calls.some(q=>q.cmd==="review-read"));
 await button(list,"Review Synthetic follow-up due now").listeners.click();
 assert.deepEqual(Array.from(p.calls.at(-1).ids),[f.due]);
 assert.match(chat.textContent,/Reviewed planning inputs in this local store/);
 await button(chat,"Remove follow-up reminder").listeners.click();
 assert.match(chat.textContent,/No follow-up reminder saved/);
 await button(list,"Review Synthetic follow-up due now").listeners.click();
 assert.match(chat.textContent,/This follow-up has changed/);
 assert.equal(chat.children.filter(n=>n.textContent.includes("Reviewed planning inputs in this local store")).length,1);
 await p.get("open-account-setup").listeners.click();
 await p.get("skip-account-setup").listeners.click();
 const before=p.calls.length;
 await button(list,"Review Synthetic follow-up due now").listeners.click();
 assert.equal(p.calls.length,before);
 process.stdout.write(JSON.stringify({commands:p.calls.map(q=>q.cmd)}));
""")
        self.assertEqual(row["commands"], ["model-status", "local-day-briefing", "local-day-briefing",
                                          "local-day-briefing", "local-day-briefing", "local-day-briefing", "local-day-briefing",
                                          "review-read", "review-followup-remove", "review-read"])
        self.assertFalse(fixture.predictor.requests)
        self.assertFalse(broker.effects())

    def test_burst_of_due_followups_uses_one_notice_and_a_fresh_local_list(self):
        from datetime import datetime, timezone
        from evidence.run_reviewed_next_step_http import admit
        from tests.test_local_work_exclusion_peer import HTTPTests

        fixture = HTTPTests()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        fixture.server.agent.clock = lambda: datetime(2031, 7, 15, 14, tzinfo=timezone.utc)
        broker = fixture.server.broker
        due_ids = []
        for number in range(1, 6):
            review = admit(broker, f"followup-{number}", title=f"Synthetic due {number}", role="response-awaited",
                           time_form="unresolved", start=None, end=None, earliest=None,
                           deadline=None, minutes=None, work_key=None)
            due_ids.append(review)
            status, response = fixture.post({"cmd": "review-read", "ids": [review]})
            self.assertEqual(status, 200)
            item, = response["rows"]
            status, _ = fixture.post(dict(cmd="review-followup-set", id=review,
                day="2031-07-14" if number <= 4 else "2031-07-16", zone="UTC", human_confirmed=True,
                source_sha256=item["citation"]["sha256"], generation=item["citation"]["grant_generation"],
                store_epoch=item["response_store_epoch"]))
            self.assertEqual(status, 200)
        payload = dict(removed=due_ids[3], token=fixture.server.token, origin=f"http://127.0.0.1:{fixture.server.bound_port}")
        result = self.run_script("const f="+json.dumps(payload)+";"+r"""
 const assert=require("node:assert/strict"),p=await boot(),chat=p.get("chat-transcript");
 const walk=n=>[n,...n.children.flatMap(walk)];
 p.run('Date=class extends Date {constructor(...args){super(...(args.length?args:["2031-07-15T14:00:00Z"]));}}');
 const post=async q=>{
   const response=await fetch(f.origin+"/api",{method:"POST",body:JSON.stringify(q),headers:{
     "Content-Type":"application/json","Origin":f.origin,"Sec-Fetch-Site":"same-origin","X-Imperium-Session":f.token}});
   if(!response.ok)throw Error("HTTP "+response.status);
   return response.json();
 };
 p.handlers["local-day-briefing"]=post;
 const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
 const notices=()=>chat.children.filter(n=>n.textContent.startsWith("Follow-up reminder"));
 const button=(root,label)=>walk(root).find(n=>n._text===label&&n.listeners.click);
 await say("Show my daily briefing");
 assert.equal(notices().length,1);
 const [digest]=notices();
 assert.match(digest.textContent,/4 reviewed follow-ups are due/);
 assert.doesNotMatch(digest.textContent,/Synthetic due/);
 await say("Show my daily briefing");
 assert.equal(notices().length,1);
 p.handlers["review-read"]=p.handlers["review-followup-remove"]=post;
 await button(digest,"Review due follow-ups").listeners.click();
 const prior=chat.children.find(n=>n.textContent.startsWith("Due local follow-ups"));
 await button(prior,"Review Synthetic due 4").listeners.click();
 assert.deepEqual(Array.from(p.calls.at(-1).ids),[f.removed]);
 await button(chat,"Remove follow-up reminder").listeners.click();
 assert.match(digest.textContent,/3 reviewed follow-ups are due/);
 prior.remove();
 await button(digest,"Review due follow-ups").listeners.click();
 const fresh=chat.children.find(n=>n.textContent.startsWith("Due local follow-ups"));
 for(const number of [1,2,3])assert.ok(button(fresh,"Review Synthetic due "+number));
 for(const number of [4,5])assert.ok(!button(fresh,"Review Synthetic due "+number));
 fresh.remove();
 const opened=deferred(),release=deferred();
 p.handlers["local-day-briefing"]=async q=>{const result=await post(q);opened.resolve();await release.promise;return result;};
 const request=button(digest,"Review due follow-ups").listeners.click();
 await opened.promise;
 await button(digest,"Dismiss follow-up notice").listeners.click();
 release.resolve();
 await request;
 assert.equal(notices().length,0);
 assert.ok(!chat.children.some(n=>n.textContent.startsWith("Due local follow-ups")));
 p.handlers["local-day-briefing"]=post;
 await say("Show my daily briefing");
 assert.equal(notices().length,0);
 await say("Show my due follow-up reminders");
 const list=chat.children.find(n=>n.textContent.startsWith("Due local follow-ups"));
 for(const number of [1,2,3])assert.ok(button(list,"Review Synthetic due "+number));
 for(const number of [4,5])assert.ok(!button(list,"Review Synthetic due "+number));
 process.stdout.write(JSON.stringify(p.calls.map(q=>q.cmd)));
""")
        self.assertEqual(result, ["model-status"] + ["local-day-briefing"] * 3 +
                         ["review-read", "review-followup-remove"] + ["local-day-briefing"] * 4)
        self.assertFalse(fixture.predictor.requests)
        self.assertFalse(broker.effects())

    def test_dismissing_followup_notice_keeps_saved_reminder_and_suppresses_late_inspection(self):
        from datetime import datetime, timezone
        from evidence.run_reviewed_next_step_http import admit
        from tests.test_local_work_exclusion_peer import HTTPTests

        fixture = HTTPTests()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        fixture.server.agent.clock = lambda: datetime(2031, 7, 15, 14, tzinfo=timezone.utc)
        broker = fixture.server.broker
        review = admit(broker, "dismiss-followup", title="Synthetic awaiting response", role="response-awaited",
                       time_form="unresolved", start=None, end=None, earliest=None, deadline=None,
                       minutes=None, work_key=None)
        status, response = fixture.post({"cmd": "review-read", "ids": [review]})
        self.assertEqual(status, 200)
        item, = response["rows"]
        binding = dict(id=review, source_sha256=item["citation"]["sha256"],
                       generation=item["citation"]["grant_generation"],
                       store_epoch=item["response_store_epoch"], human_confirmed=True, zone="UTC")
        payload = dict(binding=binding, token=fixture.server.token,
                       origin=f"http://127.0.0.1:{fixture.server.bound_port}")
        rows = self.run_script("const f="+json.dumps(payload)+";"+r"""
 const assert=require("node:assert/strict"),rows=[];
 const post=async body=>{
   const response=await fetch(f.origin+"/api",{method:"POST",body:JSON.stringify(body),headers:{
     "Content-Type":"application/json","Origin":f.origin,"Sec-Fetch-Site":"same-origin","X-Imperium-Session":f.token}});
   if(!response.ok)throw Error("HTTP "+response.status);
   return response.json();
 };
 for(const mode of ["read-pending","opted-out","rescheduled"]){
   await post({cmd:"review-followup-set",...f.binding,day:"2031-07-14"});
   const p=await boot(),chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   p.run('Date=class extends Date {constructor(...args){super(...(args.length?args:["2031-07-15T14:00:00Z"]));}}');
   p.handlers["local-day-briefing"]=post;
   const opened=deferred(),release=deferred();
   p.handlers["review-read"]=async q=>{const result=await post(q);opened.resolve();await release.promise;return result;};
   p.get("chat-text").value="Show my daily briefing";
   await p.run("sendChat({preventDefault(){}})");
   const button=(root,label)=>walk(root).find(n=>n._text===label&&n.listeners.click);
   const toggle=button(chat,"Refresh briefing when I return after 15 minutes");
   await toggle.listeners.click();
   let now=1700000000000;
   const returnToChat=async()=>{
     p.run("Date.now=()=>"+now+";window.dispatchEvent({type:'blur'});");
     now+=901000;
     p.run("Date.now=()=>"+now);
     await p.run("window.onFocus()");
     for(let n=0;n<180&&p.run("chatBusy");n++)await new Promise(resolve=>setTimeout(resolve,5));
   };
   const notices=()=>chat.children.filter(n=>n.textContent.startsWith("Follow-up reminder"));
   await returnToChat();
   const [notice]=notices();
   assert.ok(notice);
   const dismiss=button(notice,"Dismiss follow-up notice");
   const inspect=button(notice,"Review this follow-up");
   assert.ok(dismiss&&inspect);
   const doc=p.run("document");
   El.prototype.focus=function(){doc.activeElement=this;};
   let pending;
   if(mode==="read-pending"){
     pending=inspect.listeners.click();
     await opened.promise;
   }else if(mode==="opted-out")await toggle.listeners.click();
   const calls=p.calls.length;
   dismiss.focus();
   await dismiss.listeners.click();
   assert.equal(notices().length,0);
   assert.equal(doc.activeElement,p.get("chat-text"));
   if(pending){release.resolve();await pending;}
   await inspect.listeners.click();
   assert.equal(p.calls.length,calls);
   assert.doesNotMatch(chat.textContent,/Reviewed planning inputs in this local store/);
   const saved=await post({cmd:"review-read",ids:[f.binding.id]});
   assert.deepEqual(saved.rows[0].followup_reminder,{day:"2031-07-14",zone:"UTC"});
   if(mode==="opted-out")await toggle.listeners.click();
   await returnToChat();
   assert.equal(notices().length,0);
   if(mode==="rescheduled"){
     await post({cmd:"review-followup-set",...f.binding,day:"2031-07-15"});
     await returnToChat();
     assert.equal(notices().length,1);
     assert.match(notices()[0].textContent,/2031-07-15/);
     assert.ok(button(notices()[0],"Review this follow-up"));
   }
   rows.push({mode,commands:p.calls.map(q=>q.cmd)});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(mode=row["mode"]):
                mode = row["mode"]
                expected = ["model-status", "local-day-briefing", "local-day-briefing"]
                if mode == "read-pending":
                    expected.append("review-read")
                expected.append("local-day-briefing")
                if mode == "rescheduled":
                    expected.append("local-day-briefing")
                self.assertEqual(row["commands"], expected)
        self.assertFalse(broker.effects())
        self.assertFalse(fixture.predictor.requests)

    def test_followup_reminder_opens_only_the_current_saved_review(self):
        from datetime import datetime, timezone
        from evidence.run_reviewed_next_step_http import admit
        from tests.test_local_work_exclusion_peer import HTTPTests

        fixture = HTTPTests()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        fixture.server.agent.clock = lambda: datetime(2031, 7, 15, 14, tzinfo=timezone.utc)
        broker = fixture.server.broker
        review = admit(broker, "followup", title="Synthetic waiting reply", role="response-awaited", time_form="unresolved",
                       start=None, end=None, earliest=None, deadline=None, minutes=None, work_key=None)
        status, response = fixture.post({"cmd": "review-read", "ids": [review]})
        self.assertEqual(status, 200)
        item, = response["rows"]
        binding = dict(id=review, source_sha256=item["citation"]["sha256"],
                       generation=item["citation"]["grant_generation"],
                       store_epoch=item["response_store_epoch"], human_confirmed=True)
        payload = dict(binding=binding, token=fixture.server.token,
                       origin=f"http://127.0.0.1:{fixture.server.bound_port}")
        rows = self.run_script("const f="+json.dumps(payload)+";"+r"""
 const assert=require("node:assert/strict"), rows=[];
 const post=async body=>{
   const response=await fetch(f.origin+"/api",{method:"POST",body:JSON.stringify(body),headers:{
     "Content-Type":"application/json","Origin":f.origin,"Sec-Fetch-Site":"same-origin","X-Imperium-Session":f.token}});
   if(!response.ok)throw Error("HTTP "+response.status+JSON.stringify(body));
   return response.json();
 };
 for(const mode of ["current","rescheduled","removed","setup","clear","epoch","resolved"]){
   await post({cmd:"review-followup-set",...f.binding,day:"2031-07-14",zone:"UTC"});
   const p=await boot(),chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   p.run('Date=class extends Date {constructor(...args){super(...(args.length?args:["2031-07-15T14:00:00Z"]));}}');
   p.handlers["local-day-briefing"]=post;
   p.handlers["review-read"]=async q=>{
     const result=await post(q);
     if(mode==="epoch")result.rows[0].response_store_epoch="22222222-2222-4222-8222-222222222222";
     return result;
   };
   p.get("chat-text").value="Show my daily briefing";
   await p.run("sendChat({preventDefault(){}})");
   const button=(root,label)=>walk(root).find(n=>n._text===label&&n.listeners.click);
   await button(chat,"Refresh briefing when I return after 15 minutes").listeners.click();
   p.run("Date.now=()=>1700000000000;window.dispatchEvent({type:'blur'});Date.now=()=>1700000901000;");
   await p.run("window.onFocus()");
   for(let n=0;n<180&&p.run("chatBusy");n++)await new Promise(resolve=>setTimeout(resolve,5));
   const notice=chat.children.find(n=>n.textContent.startsWith("Follow-up reminder"));
   assert.ok(notice);
   const inspect=button(notice,"Review this follow-up");
   assert.ok(inspect);
   assert.ok(!p.calls.some(q=>q.cmd==="review-read"));
   if(mode==="rescheduled")await post({cmd:"review-followup-set",...f.binding,day:"2031-07-16",zone:"UTC"});
   if(mode==="removed")await post({cmd:"review-followup-remove",...f.binding});
   if(mode==="resolved")await post({cmd:"review-response-resolve",...f.binding});
   if(mode==="setup"){
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
   }
   if(mode==="clear")await p.run("clearChat()");
   await inspect.listeners.click();
   rows.push({mode,calls:p.calls,text:chat.textContent});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(mode=row["mode"]):
                mode = row["mode"]
                expected = [{"cmd": "model-status"}, {"cmd": "local-day-briefing"}, {"cmd": "local-day-briefing"}]
                if mode == "clear":
                    expected.append({"cmd": "chat-clear"})
                elif mode != "setup":
                    expected.append({"cmd": "review-read", "ids": [review]})
                self.assertEqual(row["calls"], expected)
                self.assertEqual("Reviewed planning inputs in this local store" in row["text"], mode == "current")
                self.assertEqual("This follow-up has changed" in row["text"],
                                 mode in ("rescheduled", "removed", "epoch", "resolved"))
        self.assertFalse(broker.effects())
        self.assertFalse(fixture.predictor.requests)

    def test_briefing_refresh_drops_followup_alert_from_previous_setup(self):
        row = self.run_script(r"""
 const p=await boot();
 const pending=deferred(), started=deferred();
 const row={id:"11111111-1111-4111-8111-111111111111",standing:"human-admitted-planning",
   human:{title:"Synthetic follow-up",role:"response-awaited",state:"open",applicability:"applicable"},
   citation:{sha256:"a".repeat(64),grant_generation:9},
   response_store_epoch:"22222222-2222-4222-8222-222222222222",
   followup_reminder:{day:"2000-01-01",zone:"America/Chicago"}};
 const plan={status:"answered",tool:"day.reviewed",authority:"read-only-tools",reply:"Current inputs",effects:[],
   data:{authority:"proposal-only",effects:[],rows:[row],conflicts:[],ineligible:[row.id],omitted:[],
     proposal:{authority:"proposal-only",unmet:[],hard_conflicts:[],blocks:[]}}};
 const transcript=p.get("chat-transcript");
 const walk=n=>[n,...n.children.flatMap(walk)];
 const notices=()=>transcript.children.filter(n=>n.textContent.startsWith("Follow-up reminder")).length;
 p.handlers["local-day-briefing"]=()=>({...plan,data:{coverage:"no reviewed rows selected",effects:[]}});
 p.get("chat-text").value="Show my daily briefing";
 await p.run("sendChat({preventDefault(){}})");
 await walk(transcript).find(n=>n._text==="Update the briefing when I save or remove reviewed planning inputs").listeners.click();
 const refresh=()=>p.run('refreshBriefingAfterReviewChange("saved")');
 p.handlers["local-day-briefing"]=()=>{started.resolve();return pending.promise;};
 refresh();
 await started.promise;
 await p.get("open-account-setup").listeners.click();
 await p.get("skip-account-setup").listeners.click();
 pending.resolve(plan);
 await flush();
 const late=notices();
 p.handlers["local-day-briefing"]=()=>plan;
 refresh();
 await flush();
 refresh();
 await flush();
 process.stdout.write(JSON.stringify({late,after:notices(),busy:p.run("chatBusy"),calls:p.calls.map(q=>q.cmd)}));
""")
        self.assertEqual(row['late'], 0)
        self.assertEqual(row['after'], 1)
        self.assertFalse(row['busy'])
        self.assertEqual(row['calls'], ['model-status'] + ['local-day-briefing'] * 4)

    def test_dated_plan_and_two_day_preview_discard_old_setup_results(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const two of [false,true]){
   const p=await boot(), pending=deferred(), started=deferred();
   const day="2030-12-03", zone="UTC";
   const stamp=(d)=>d+"T00:00:00Z";
   const scope=(d,end)=>({day:d,zone,day_start:stamp(d),start:stamp(d),end:stamp(end),today_remaining:false});
   const plan={status:"answered",tool:"day.reviewed",authority:"read-only-tools",reply:"No plan",
     effects:[],data:{effects:[],coverage:"no reviewed rows selected",selected_day:scope(day,"2030-12-04")}};
   if(two) plan.data.following_day=scope("2030-12-04","2030-12-05");
   const cmd=two?"reviewed-plan-two-dates":"reviewed-plan-on-date";
   p.handlers[cmd]=()=>{started.resolve();return pending.promise;};
   const run=()=>p.run(two ? 'previewTwoDates({day:"2030-12-03",zone:"UTC"},()=>true)' :
     'planOnReviewedDate("2030-12-03","UTC")');
   const work=run();
   await started.promise;
   await p.get("open-account-setup").listeners.click();
   await p.get("skip-account-setup").listeners.click();
   pending.resolve(plan);
   await work;
   const transcript=p.get("chat-transcript"), stale=transcript.textContent;
   p.handlers[cmd]=()=>plan;
   await run();
   rows.push({two,stale,fresh:transcript.textContent,busy:p.run("chatBusy"),reads:p.calls.filter(q=>q.cmd===cmd).length});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(two_dates=row['two']):
                self.assertEqual(row['stale'], '')
                self.assertIn('There are no current reviewed items', row['fresh'])
                self.assertFalse(row['busy'])
                self.assertEqual(row['reads'], 2)

    def test_local_planning_proposals_drop_results_from_earlier_setup(self):
        rows = self.run_script(r"""
 const pairs=[
   ["Plan my day with a break: 10 minutes after 45 minutes of work.","reviewed-day-focus-break"],
   ["Plan my day with a break: 10 minutes after 45 minutes of work on 2030-12-03 in UTC.","reviewed-plan-on-date-focus-break"],
   ["Plan my day with transition time: 10 minutes.","reviewed-day-fixed-buffer"],
   ["Plan reviewed inputs","reviewed-day-plan"]
 ];
 const rows=[];
 for(const [message,command] of pairs)for(const rejects of [false,true]){
   const p=await boot(), pending=deferred(), started=deferred();
   const answer={status:"answered",tool:"day.reviewed",authority:"read-only-tools",reply:"Empty plan",
     effects:[],data:{effects:[],coverage:"no reviewed rows selected"}};
   const say=()=>{p.get("chat-text").value=message;return p.run("sendChat({preventDefault(){}})");};
   const transcript=p.get("chat-transcript");
   const output=()=>transcript.textContent.includes("There are no current reviewed items");
   const staleOutput=()=>output() || /proposal was unavailable|response could not be read/.test(transcript.textContent);
   p.handlers[command]=async()=>{
     started.resolve();
     const result=await pending.promise;
     if(rejects)throw new Error("synthetic read failure");
     return result;
   };
   const work=say();
   await started.promise;
   await p.get("open-account-setup").listeners.click();
   await p.get("skip-account-setup").listeners.click();
   pending.resolve(answer);
   await work;
   const stale=staleOutput();
   p.handlers[command]=()=>answer;
   await say();
   rows.push({command,rejects,stale,fresh:output(),busy:p.run("chatBusy")});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 8)
        for row in rows:
            with self.subTest(command=row['command'], rejects=row['rejects']):
                self.assertFalse(row['stale'])
                self.assertTrue(row['fresh'])
                self.assertFalse(row['busy'])

    def test_canvas_deadline_handoff_requires_current_setup(self):
        row = self.run_script(r"""
 const calls=[], entered=deferred(), held=deferred();
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){calls.push(q);return null;}}}},"canvas");
 await p.get("skip-account-setup").listeners.click();
 const change=async()=>{
   await p.get("open-account-setup").listeners.click();
   await p.get("skip-account-setup").listeners.click();
 };
 const say=async()=>{p.get("chat-text").value="What is due tomorrow in UTC?";await p.run("sendChat({preventDefault(){}})");};
 const transcript=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
 const forms=()=>walk(transcript).filter(n=>n.listeners.submit&&n.textContent.includes("Find Canvas course"));
 const pick=async()=>{const form=forms().at(-1);form.children[0].children[0].value="ACCT";
   await form.listeners.submit({preventDefault(){}});};
 p.handlers["reviewed-deadlines-on-date"]=()=>{entered.resolve();return held.promise;};
 const work=say();
 await entered.promise;
 await change();
 held.resolve({});
 await work;
 const lateForms=forms().length;
 p.handlers["reviewed-deadlines-on-date"]=()=>({});
 await say();
 await change();
 await pick();
 const staleCalls=calls.length;
 await say();
 await pick();
 process.stdout.write(JSON.stringify({lateForms,staleCalls,calls,busy:p.run("chatBusy")}));
""")
        self.assertEqual(row, {'lateForms': 0, 'staleCalls': 0, 'calls': [{'course_clue': 'ACCT'}],
                               'busy': False})

    def test_deadline_window_retires_pending_result_on_setup_change(self):
        result = self.run_script(r"""
 const p=await boot();
 const pending=deferred(), started=deferred();
 const answer={status:"rejected",reason:"agent-context-too-large"};
 const say=()=>{p.get("chat-text").value="Show reviewed deadlines for the next seven days in UTC.";
   return p.run("sendChat({preventDefault(){}})");};
 const text=()=>p.get("chat-transcript").textContent;
 p.handlers["reviewed-deadlines-next-seven"]=()=>{started.resolve();return pending.promise;};
 const work=say();
 await started.promise;
 await p.get("open-account-setup").listeners.click();
 await p.get("skip-account-setup").listeners.click();
 pending.resolve(answer);
 await work;
 const stale=text();
 p.handlers["reviewed-deadlines-next-seven"]=()=>answer;
 await say();
 process.stdout.write(JSON.stringify({stale,fresh:text(),busy:p.run("chatBusy"),
   reads:p.calls.filter(q=>q.cmd==="reviewed-deadlines-next-seven").length}));
""")
        self.assertNotIn('exceeds this view’s size limit', result['stale'])
        self.assertIn('exceeds this view’s size limit', result['fresh'])
        self.assertFalse(result['busy'])
        self.assertEqual(result['reads'], 2)

    def test_reviewed_week_retires_pending_reads_and_old_controls_after_setup(self):
        result = self.run_script(r"""
 const p=await boot();
 const pending=deferred(), started=deferred();
 const transcript=p.get("chat-transcript"), walk=n=>[n,...n.children.flatMap(walk)];
 const cards=()=>transcript.children.filter(n=>n.textContent.startsWith("Reviewed week"));
 const reads=()=>p.calls.filter(q=>q.cmd==="reviewed-plan-on-date").length;
 const say=()=>{p.get("chat-text").value="Show my reviewed week in UTC";return p.run("sendChat({preventDefault(){}})");};
 const change=async()=>{
   await p.get("open-account-setup").listeners.click();
   await p.get("skip-account-setup").listeners.click();
 };
 p.handlers["reviewed-plan-on-date"]=()=>({});
 await say();
 const actions=walk(cards()[0]).filter(n=>n.listeners.click);
 await change();
 for(const button of actions)await button.listeners.click();
 const oldReads=reads();
 const oldCalls=p.calls.length;
 p.handlers["reviewed-plan-on-date"]=()=>{started.resolve();return pending.promise;};
 const fetching=say();
 await started.promise;
 await change();
 pending.resolve({});
 await fetching;
 const retired={cards:cards().length,reads:reads(),busy:p.run("chatBusy")};
 p.handlers["reviewed-plan-on-date"]=()=>({});
 await say();
 process.stdout.write(JSON.stringify({oldReads,oldCalls,retired,cards:cards().length,reads:reads()}));
""")
        self.assertEqual(result, {
            'oldReads': 7, 'oldCalls': 8,
            'retired': {'cards': 1, 'reads': 8, 'busy': False},
            'cards': 2, 'reads': 15,
        })

    def test_saved_browser_review_retires_at_account_setup(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const mode of ["source-card","old-list","late-list","late-preview","fresh"]){
   const p=await boot(), entered=deferred(), held=deferred();
   const id="00000000-0000-4000-8000-000000000004";
   const row={id,source_id:"selected:"+id,sha256:"a".repeat(64),url:"https://class.example.test/notes",
     kind:"text",eligible:true};
   const listing={status:"saved-browser-sources-v1",items:[row],truncated:false,omitted:0,excluded:0};
   p.handlers["browser-selection-saved"]=()=>mode==="late-list"?(entered.resolve(),held.promise):listing;
   p.handlers["browser-selection-saved-preview"]=()=>mode==="late-preview"?(entered.resolve(),held.promise):{};
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   const transcript=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const button=label=>walk(transcript).find(n=>n._text===label && n.listeners.click);
   const change=async()=>{
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
   };
   if(mode==="source-card"){
     await say("Show local source access");
     await change();
     await button("Show saved browser selections").listeners.click();
   }else if(mode==="late-list"){
     const pending=say("Show saved browser selections");
     await entered.promise;
     await change();
     held.resolve(listing);
     await pending;
   }else{
     await say("Show saved browser selections");
     if(mode==="old-list")await change();
     const pending=button("Preview saved text").listeners.click();
     if(mode==="late-preview"){
       await entered.promise;
       await change();
       held.resolve({});
     }
     await pending;
   }
   rows.push({mode,calls:p.calls.map(q=>q.cmd),shown:Boolean(button("Preview saved text")),
     error:transcript.textContent.includes("This saved selection changed"),busy:p.run("chatBusy")});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(mode=row['mode']):
                mode = row['mode']
                expected = ["model-status"]
                if mode != "source-card":
                    expected.append("browser-selection-saved")
                if mode in ("late-preview", "fresh"):
                    expected.append("browser-selection-saved-preview")
                self.assertEqual(row["calls"], expected)
                self.assertEqual(row["shown"], mode not in ("source-card", "late-list"))
                self.assertEqual(row["error"], mode == "fresh")
                self.assertFalse(row["busy"])

    def test_work_estimate_form_refuses_an_old_setup(self):
        row = self.run_script(r"""
 const p=await boot(), chat=p.get("chat-transcript");
 const walk=n=>[n,...n.children.flatMap(walk)];
 const offer=()=>p.run(`{
   const item=addEntry("chat-assistant","Fixture","Plan","");
   offerPlanningEstimate(item,{id:"00000000-0000-4000-8000-000000000004",
     human:{title:"Synthetic task"},standing:"human-admitted-planning",
     normalized:{schedule_eligible:true,state:"open",role:"assignment-due",minutes:30},
     citation:{sha256:"a".repeat(64),grant_generation:1}},()=>true);
 }`);
 const fill=async()=>{
   await walk(chat).findLast(n=>n._text==="Try a different work estimate").listeners.click();
   const form=walk(chat).findLast(n=>n.listeners.submit);
   walk(form).find(n=>n.type==="number").value="45";
   return ()=>form.listeners.submit({preventDefault(){}});
 };
 offer();
 const submit=await fill();
 await p.get("open-account-setup").listeners.click();
 await p.get("skip-account-setup").listeners.click();
 await submit();
 const stale=p.calls.map(q=>q.cmd);
 offer();
 await (await fill())();
 process.stdout.write(JSON.stringify({stale,fresh:p.calls.map(q=>q.cmd)}));
""")
        self.assertEqual(row, {"stale": ["model-status"],
                              "fresh": ["model-status", "reviewed-day-work-estimate"]})

    def test_planning_followup_forms_refuse_dispatch_after_setup_changes(self):
        row = self.run_script(r"""
 const p=await boot(), chat=p.get("chat-transcript");
 const walk=n=>[n,...n.children.flatMap(walk)];
 const offer=()=>p.run(`{
   const item=addEntry("chat-assistant","Fixture","Plan","");
   offerFocusBreak(item,()=>true);
   offerReviewedDatePicker(item,()=>true);
   offerTwoDatePreview(item,{day:"2030-03-10",zone:"UTC"},()=>true);
 }`);
 const button=label=>walk(chat).findLast(n=>n._text===label && n.listeners.click);
 const fill=async()=>{
   await button("Try one break").listeners.click();
   const pause=walk(chat).findLast(n=>n.listeners.submit);
   const numbers=walk(pause).filter(n=>n.type==="number");
   numbers[0].value="25";
   numbers[1].value="5";
   await button("Plan a specific date").listeners.click();
   const date=walk(chat).findLast(n=>n.listeners.submit);
   walk(date).find(n=>n.type==="date").value="2030-03-10";
   walk(date).find(n=>n.type==="text").value="UTC";
   return async()=>{
     await pause.listeners.submit({preventDefault(){}});
     await date.listeners.submit({preventDefault(){}});
     await button("Include the following date").listeners.click();
   };
 };
 offer();
 const old=await fill();
 await p.get("open-account-setup").listeners.click();
 await p.get("skip-account-setup").listeners.click();
 await old();
 const stale=p.calls.map(q=>q.cmd);
 offer();
 await (await fill())();
 process.stdout.write(JSON.stringify({stale,fresh:p.calls.map(q=>q.cmd)}));
""")
        self.assertEqual(row, {"stale": ["model-status"],
                              "fresh": ["model-status", "reviewed-day-focus-break",
                                        "reviewed-plan-on-date", "reviewed-plan-two-dates"]})

    def test_briefing_deadline_buttons_require_the_same_setup(self):
        row = self.run_script(r"""
 const p=await boot(), chat=p.get("chat-transcript");
 const walk=n=>[n,...n.children.flatMap(walk)];
 const offer=()=>p.run('offerBriefingDeadlineWindows(addEntry("chat-assistant","Fixture","Briefing",""),()=>true)');
 const click=label=>walk(chat).findLast(n=>n._text===label && n.listeners.click).listeners.click();
 const labels=["Review upcoming deadlines","Review deadlines from the previous seven days"];
 offer();
 await p.get("open-account-setup").listeners.click();
 await p.get("skip-account-setup").listeners.click();
 for(const label of labels)await click(label);
 const stale=p.calls.map(q=>q.cmd);
 offer();
 for(const label of labels)await click(label);
 process.stdout.write(JSON.stringify({stale,fresh:p.calls.map(q=>q.cmd)}));
""")
        self.assertEqual(row, {"stale": ["model-status"],
                               "fresh": ["model-status", "reviewed-deadlines-next-seven",
                                         "reviewed-deadlines-previous-seven"]})

    def test_planning_discovery_buttons_retire_across_setup(self):
        row = self.run_script(r"""
 const p=await boot(), chat=p.get("chat-transcript");
 const walk=n=>[n,...n.children.flatMap(walk)];
 const button=label=>walk(chat).findLast(n=>n._text===label && n.listeners.click);
 const offer=()=>p.run(`{
   const entry=addEntry("chat-assistant","Fixture","Saved review","");
   offerSavedPlanningWindows(entry,()=>true);
   offerPlanningReviewQueue(entry,()=>true,chatTicket);
   offerExactPlanningItem(entry,{id:"fixture",title:"Saved task",role:"assignment-due",citation:{}},()=>true,chatTicket);
 }`);
 const clickBoth=async()=>{
   await button("Review saved work windows").listeners.click();
   await button("Inspect this planning item").listeners.click();
   await button("Open current planning review queue").listeners.click();
   await button("Check current planning source coverage").listeners.click();
 };
 offer();
 await p.get("open-account-setup").listeners.click();
 await p.get("skip-account-setup").listeners.click();
 await clickBoth();
 const stale=p.calls.map(q=>q.cmd);
 offer();
 await clickBoth();
 process.stdout.write(JSON.stringify({stale,fresh:p.calls.map(q=>q.cmd)}));
""")
        self.assertEqual(row, {"stale": ["model-status"],
                               "fresh": ["model-status", "planning-preference-list", "review-read",
                                         "reviewed-day-plan", "reviewed-day-plan"]})

    def test_admitted_placement_controls_retire_after_account_setup(self):
        row = self.run_script(r"""
 const p=await boot(), transcript=p.get("chat-transcript");
 const walk=n=>[n,...n.children.flatMap(walk)];
 const button=label=>walk(transcript).findLast(n=>n._text===label && n.listeners.click);
 const offer=()=>p.run('offerExactItemPlacement(addEntry("chat-assistant","Fixture","Saved review",""),' +
   '{id:"00000000-0000-4000-8000-000000000004",human:{},citation:{}}, () => true, chatTicket)');
 await offer();
 const today=button("See where this reviewed item fits");
 await button("Check this item on a date").listeners.click();
 const form=walk(transcript).findLast(n=>n.listeners.submit);
 walk(form).find(n=>n.type==="date").value="2030-12-03";
 walk(form).find(n=>n.type==="text").value="UTC";
 await p.get("open-account-setup").listeners.click();
 await p.get("skip-account-setup").listeners.click();
 await today.listeners.click();
 await form.listeners.submit({preventDefault(){}});
 const stale=p.calls.map(q=>q.cmd);
 await offer();
 await button("See where this reviewed item fits").listeners.click();
 process.stdout.write(JSON.stringify({stale, fresh:p.calls.map(q=>q.cmd),busy:p.run("chatBusy")}));
""")
        self.assertEqual(row, {"stale": ["model-status"], "fresh": ["model-status", "reviewed-day-briefing"], "busy": False})

    def test_reviewed_planning_inspection_retires_a_failed_read_after_setup(self):
        row = self.run_script(r"""
 const p=await boot(), held=deferred(), started=deferred();
 const say=()=>p.run('offerReviewedPlanningInputs(addNoteCard, () => true, chatTicket)');
 p.run('let addNoteCard = addEntry("chat-assistant", "Local plan", "Fixture plan", "")');
 p.handlers["reviewed-day-plan"]=()=>({status:"answered",tool:"day.reviewed",authority:"read-only-tools",reply:"Empty plan",
   effects:[],data:{coverage:"no reviewed rows selected",effects:[]}});
 p.handlers["review-inspect"]=()=>{started.resolve();return held.promise.then(()=>{throw Error("synthetic failure");});};
 const transcript=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
 const button=()=>walk(transcript).findLast(n=>n._text==="Inspect reviewed planning inputs" && n.listeners.click);
 await say();
 const original=button(), pending=original.listeners.click();
 await started.promise;
 await p.get("open-account-setup").listeners.click();
 await p.get("skip-account-setup").listeners.click();
 held.resolve();
 await pending;
 const staleStatus=transcript.textContent.includes("Reviewed planning could not be read.");
 await original.listeners.click();
 const staleReads=p.calls.filter(q=>q.cmd==="review-inspect").length;
 p.handlers["review-inspect"]=()=>({items:[],truncated:false});
 p.handlers["review-read"]=()=>({rows:[],omitted:[]});
 await say();
 await button().listeners.click();
 process.stdout.write(JSON.stringify({staleStatus,staleReads,busy:p.run("chatBusy"),
   fresh:transcript.textContent.includes("No eligible reviewed inputs")}));
""")
        self.assertEqual(row, {"staleStatus": False, "staleReads": 1, "busy": False, "fresh": True})

    def test_planning_source_coverage_retires_pending_result_on_setup_change(self):
        row = self.run_script(r"""
 const p=await boot();
 const pending=deferred(), started=deferred();
 const plan={status:"answered",tool:"day.reviewed",authority:"read-only-tools",reply:"Empty plan",effects:[],
   data:{coverage:"no reviewed rows selected",effects:[]}};
 p.handlers["reviewed-day-plan"]=()=>{started.resolve();return pending.promise;};
 const say=()=>{p.get("chat-text").value="Show reviewed planning coverage";return p.run("sendChat({preventDefault(){}})");};
 const count=()=>p.get("chat-transcript").children.filter(n=>n.textContent.startsWith("Reviewed planning coverage")).length;
 const opening=say();
 await started.promise;
 await p.get("open-account-setup").listeners.click();
 await p.get("skip-account-setup").listeners.click();
 pending.resolve(plan);
 await opening;
 const stale=count();
 p.handlers["reviewed-day-plan"]=()=>plan;
 await say();
 process.stdout.write(JSON.stringify({stale,fresh:count(),busy:p.run("chatBusy"),calls:p.calls.map(q=>q.cmd)}));
""")
        self.assertEqual(row, {
            'stale': 0, 'fresh': 1, 'busy': False,
            'calls': ['model-status', 'reviewed-day-plan', 'reviewed-day-plan'],
        })

    def test_planning_search_and_queue_expire_on_account_setup_change(self):
        rows = self.run_script(r"""
 const rows=[];
 for (const [show,inspect,heading] of [
   ['Find reviewed planning titles containing "Synthetic"','Inspect planning match one','Reviewed planning title search'],
   ['Show my reviewed replies and requests','Inspect planning review item one','Reviewed replies and requests']
 ]) {
   const p=await boot();
   const row={id:"11111111-1111-4111-8111-111111111111",standing:"human-admitted-planning",quote:"Reply expected",
     human:{title:"Synthetic follow-up",role:"response-awaited",state:"open",applicability:"applicable"},
     normalized:{schedule_eligible:false,ineligible_reasons:[]},
     citation:{sha256:"a".repeat(64),grant_generation:9}};
   const plan={status:"answered",tool:"day.reviewed",authority:"read-only-tools",reply:"Current inputs",effects:[],
     data:{authority:"proposal-only",effects:[],rows:[row],conflicts:[],ineligible:[row.id],omitted:[],
       proposal:{authority:"proposal-only",unmet:[],hard_conflicts:[],blocks:[]}}};
   const say=text=>{p.get("chat-text").value=text;return p.run("sendChat({preventDefault(){}})");};
   const change=async()=>{
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
   };
   const reads=()=>p.calls.filter(q=>q.cmd==="review-read");
   const titles=()=>p.get("chat-transcript").children.filter(n=>n.textContent.startsWith(heading)).length;
   p.handlers["review-read"]=()=>({authority:"proposal-only",rows:[row],omitted:[]});
   p.handlers["reviewed-day-plan"]=()=>plan;
   await say(show);
   const shown=titles();
   await change();
   await say(inspect);
   const staleReads=reads().length;
   const pending=deferred(), started=deferred();
   p.handlers["reviewed-day-plan"]=()=>{started.resolve();return pending.promise;};
   const opening=say(show);
   await started.promise;
   await change();
   pending.resolve(plan);
   await opening;
   const late=titles();
   p.handlers["reviewed-day-plan"]=()=>plan;
   await say(show);
   await say(inspect);
   rows.push({heading,shown,staleReads,late,fresh:titles(),reads:reads().map(call=>call.ids)});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(heading=row['heading']):
                self.assertEqual(row['shown'], 1)
                self.assertEqual(row['staleReads'], 0)
                self.assertEqual(row['late'], 1)
                self.assertEqual(row['fresh'], 2)
                self.assertEqual(row['reads'], [['11111111-1111-4111-8111-111111111111']])

    def test_reviewed_decision_confirmation_expires_on_account_setup_change(self):
        row = self.run_script(r"""
 const p=await boot();
 const id="11111111-1111-4111-8111-111111111111", epoch="22222222-2222-4222-8222-222222222222";
 const source={id:"33333333-3333-4333-8333-333333333333",title:"Synthetic source",role:"response-awaited",
   citation:{sha256:"a".repeat(64),grant_generation:9}};
 const entry={id,store_epoch:epoch,source,superseded:false,alternative:false,supersedes:null,
   decision:{date:"2030-12-03",title:"Synthetic decision",options:["Wait","Review"],selected:1,rationale:"Synthetic reason"}};
 p.handlers["review-decision-list"]=()=>({status:"review-decisions",effects:[],entries:[entry],unavailable:0,truncated:false});
 p.handlers["review-decision-forget"]=()=>({status:"review-decision-forgotten",id,purge:"not-run",effects:[]});
 const say=()=>{p.get("chat-text").value="Show reviewed decisions";return p.run("sendChat({preventDefault(){}})");};
 const change=async()=>{
   await p.get("open-account-setup").listeners.click();
   await p.get("skip-account-setup").listeners.click();
 };
 const transcript=p.get("chat-transcript"), walk=n=>[n,...n.children.flatMap(walk)];
 const button=label=>walk(transcript).findLast(n=>n._text===label && n.listeners.click);
 const writes=()=>p.calls.filter(q=>q.cmd==="review-decision-forget");
 await say();
 await button("Remove this decision").listeners.click();
 const old=button("Confirm decision removal");
 await change();
 await old.listeners.click();
 const before=writes().length;
 const pending=deferred(), started=deferred();
 p.handlers["review-decision-list"]=()=>{started.resolve();return pending.promise;};
 const opening=say();
 await started.promise;
 await change();
 pending.resolve({status:"review-decisions",effects:[],entries:[entry],unavailable:0,truncated:false});
 await opening;
 const lists=transcript.children.filter(n=>n.textContent.startsWith("Reviewed decisions")).length;
 const busy=p.run("chatBusy");
 p.handlers["review-decision-list"]=()=>({status:"review-decisions",effects:[],entries:[entry],unavailable:0,truncated:false});
 await say();
 await button("Remove this decision").listeners.click();
 await button("Confirm decision removal").listeners.click();
 process.stdout.write(JSON.stringify({before,lists,busy,writes:writes(),text:transcript.textContent}));
""")
        self.assertEqual(row['before'], 0)
        self.assertEqual(row['lists'], 1)
        self.assertFalse(row['busy'])
        self.assertEqual(row['writes'], [{
            'cmd': 'review-decision-forget',
            'id': '11111111-1111-4111-8111-111111111111',
            'store_epoch': '22222222-2222-4222-8222-222222222222',
            'human_confirmed': True,
        }])
        self.assertIn('Decision removed from retrieval.', row['text'])

    def test_canvas_briefing_reminders_expire_with_account_setup_view(self):
        row = self.run_script(r"""
 const p=await boot();
 const pending=deferred();
 const payload={status:"answered",tool:"day.reviewed",authority:"read-only-tools",reply:"Reviewed plan",
   effects:[],data:{effects:[]},canvas_reminders:[{title:"Prior setup reminder",day:"2030-12-02",zone:"America/Chicago"}]};
 const text=()=>p.get("chat-transcript").textContent;
 const briefing=()=>{p.get("chat-text").value="Show my daily briefing";return p.run("sendChat({preventDefault(){}})");};
 const change=async()=>{
   await p.get("open-account-setup").listeners.click();
   await p.get("skip-account-setup").listeners.click();
 };
 p.handlers["local-day-briefing"]=()=>payload;
 await briefing();
 const before=text();
 await change();
 const after=text();
 p.handlers["local-day-briefing"]=()=>pending.promise;
 const request=briefing();
 await change();
 pending.resolve(payload);
 await request;
 const late=text();
 p.handlers["local-day-briefing"]=()=>payload;
 await briefing();
 process.stdout.write(JSON.stringify({before,after,late,refreshed:text()}));
""")
        self.assertIn('Prior setup reminder', row['before'])
        self.assertNotIn('Prior setup reminder', row['after'])
        self.assertNotIn('Prior setup reminder', row['late'])
        self.assertIn('Prior setup reminder', row['refreshed'])

    def test_daily_briefing_uses_reviewed_plan_and_preserves_open_review(self):
        row = self.run_script(r"""
 const p=await boot();
 p.run('activeAttachment={id:"selected",filename:"fixture",kind:"canvas"};planningDraft={id:"review"};modelState="error"');
 const data={rows:[{id:"t",human:{title:"Read chapter"}},{id:"e",human:{title:"Class"}}],
  omitted:[{id:"stale"}],conflicts:[],ineligible:["e"],
  proposal:{unmet:[{id:"t",reason:"unknown-duration"}],blocks:[],hard_conflicts:[]}};
 p.handlers['local-day-briefing']=()=>({status:'answered',tool:'day.reviewed',authority:'read-only-tools',reply:'Proposal for the next 24 hours',effects:[],data:{...data,effects:[]},
  canvas_reminders:[{title:'Synthetic Canvas assignment',day:'2030-12-03',zone:'America/Chicago'}]});
 p.get('chat-text').value='Show my daily briefing?';await p.run('sendChat({preventDefault(){}})');
 const full=p.get('chat-transcript').textContent;
 p.handlers['local-day-briefing']=()=>({status:'answered',tool:'day.reviewed',authority:'read-only-tools',reply:'No current reviewed inputs',effects:[],data:{effects:[]}});
 p.get('chat-text').value='show my operations center';await p.run('sendChat({preventDefault(){}})');
 process.stdout.write(JSON.stringify({full,empty:p.get('chat-transcript').textContent,calls:p.calls.map(x=>x.cmd),
  review:p.run('planningDraft'),selection:p.run('activeAttachment')}));
""")
        self.assertEqual(row['calls'], ['model-status', 'local-day-briefing', 'local-day-briefing'])
        self.assertEqual(row['review'], {'id': 'review'})
        self.assertEqual(row['selection']['id'], 'selected')
        self.assertIn('1 unavailable or stale inputs', row['full'])
        self.assertIn('Read chapter · unknown duration', row['full'])
        self.assertIn('Canvas reminders due (1)', row['full'])
        self.assertIn('Synthetic Canvas assignment · 2030-12-03 · America/Chicago', row['full'])
        self.assertIn('Class · needs planning details', row['full'])
        self.assertIn('No current reviewed inputs', row['empty'])
        self.assertNotIn('Synthetic Canvas assignment', row['empty'])

    def test_planning_gaps_uses_current_reviewed_inputs_and_scoped_empty_message(self):
        row = self.run_script(r"""
 const p=await boot();
 p.run('modelState="error"');
 const body={status:"answered",tool:"day.reviewed",authority:"read-only-tools",reply:"WHOLE_PROPOSAL"};
 const data={rows:[{id:"t",human:{title:"Read chapter"}}],omitted:[{id:"old"}],conflicts:[],ineligible:[],
  proposal:{unmet:[{id:"t",reason:"unknown-duration"}],blocks:[],hard_conflicts:[]}};
 p.handlers["reviewed-day-plan"]=()=>({...body,data});
 p.get("chat-text").value="What am I missing from my plan?";await p.run("sendChat({preventDefault(){}})");
 const gaps=p.get("chat-transcript").textContent;
 p.handlers["reviewed-day-plan"]=()=>({...body,reply:"ACCOUNT_CONNECTION_CLAIM",
  data:{coverage:"no reviewed rows selected",effects:[]}});
 p.get("chat-text").value="Show planning gaps";await p.run("sendChat({preventDefault(){}})");
 process.stdout.write(JSON.stringify({gaps,empty:p.get("chat-transcript").textContent,calls:p.calls.map(x=>x.cmd)}));
""")
        self.assertEqual(row['calls'], ['model-status', 'reviewed-day-plan', 'reviewed-day-plan'])
        self.assertIn('Read chapter · unknown duration', row['gaps'])
        self.assertIn('1 reviewed input was unavailable or stale', row['gaps'])
        self.assertNotIn('WHOLE_PROPOSAL', row['gaps'])
        self.assertIn('There are no current reviewed items to plan from', row['empty'])
        self.assertNotIn('ACCOUNT_CONNECTION_CLAIM', row['empty'])

    def test_email_extraction_requires_ready_or_explicit_start_but_preview_does_not(self):
        rows=self.run_script(r'''
 const rows=[];
 for(const s of ['error','loading','stopped','ready']){
  for(const preview of [false,true]){
   const p=await boot();p.run('activeAttachment={id:"message-id",filename:"fixture.json",kind:"message"};modelState='+JSON.stringify(s));
   p.handlers['model-start']=()=>state('ready');p.handlers['message-candidates']=()=>({status:'candidates-only',candidates:[]});p.handlers['message-preview']=()=>({});
   p.get('chat-text').value=preview?'show this message':'find obligations in this email';await p.run('sendChat({preventDefault(){}})');
   rows.push({s,preview,calls:p.calls.map(x=>x.cmd),text:p.get('chat-transcript').textContent});
  }
 }
 process.stdout.write(JSON.stringify(rows));''')
        for row in rows:
            with self.subTest(state=row['s'],preview=row['preview']):
                expected=['model-status']
                if row['preview']:expected+=['message-preview']
                elif row['s']=='stopped':expected+=['model-start','message-candidates']
                elif row['s']=='ready':expected+=['message-candidates']
                self.assertEqual(row['calls'],expected)
                if not row['preview'] and row['s'] in ('error','loading'):self.assertIn('Local AI is not available',row['text'])

    def test_invalid_messages_professor_wording_releases_the_exact_claim(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const interrupted of [false,true]) {
   const calls=[], token="a".repeat(32), release=deferred();
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
     calls.push(request);
     if(request.messages_professor==="claim") return {profile:"messages-professor-review-v1",
       messages_origin:token,text:"Email my professor with subject missing quotes"};
     return release.promise;
   }}}},"canvas messages-professor");
   const pending=p.get("chat-messages-professor").listeners.click();
   await new Promise(resolve=>setImmediate(resolve));
   if(interrupted) {
     const composer=p.get("chat-text");
     composer.value="Keep my new draft";
     composer.listeners.input();
   }
   release.resolve({released:true});
   await pending;
   rows.push({interrupted,calls,text:p.get("chat-transcript").textContent,value:p.get("chat-text").value});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(interrupted=row["interrupted"]):
                self.assertEqual(row["calls"], [
                    {"messages_professor": "claim"},
                    {"messages_professor": "release", "messages_origin": "a" * 32},
                ])
                self.assertEqual("Ask in Messages with your course" in row["text"], not row["interrupted"])
                self.assertEqual("120 UTF-8 bytes" in row["text"], not row["interrupted"])
                self.assertEqual("512 UTF-8 bytes" in row["text"], not row["interrupted"])
                if row["interrupted"]:
                    self.assertEqual(row["value"], "Keep my new draft")

    def test_messages_claim_is_released_when_setup_changes_during_handoff(self):
        result = self.run_script(r"""
 const calls=[], claim=deferred(), token="a".repeat(32);
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request);
   return request.messages_professor==="claim" ? claim.promise : {released:true};
 }}}},"canvas messages-professor");
 const pending=p.get("chat-messages-professor").listeners.click();
 await p.get("open-account-setup").listeners.click();
 await p.get("skip-account-setup").listeners.click();
 claim.resolve({profile:"messages-professor-review-v1",messages_origin:token,text:"Email my professor."});
 await pending;
 process.stdout.write(JSON.stringify({calls,text:p.get("chat-transcript").textContent}));
""")
        self.assertEqual(result['calls'], [
            {'messages_professor': 'claim'},
            {'messages_professor': 'release', 'messages_origin': 'a' * 32},
        ])
        self.assertNotIn('Email my professor.', result['text'])


    def test_messages_claim_is_released_when_composer_changes_during_handoff(self):
        result = self.run_script(r"""
 const calls=[], claim=deferred(), token="a".repeat(32);
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request);
   return request.messages_professor==="claim" ? claim.promise : {released:true};
 }}}},"canvas messages-professor");
 const pending=p.get("chat-messages-professor").listeners.click();
 const composer=p.get("chat-text");
 composer.value="My new draft";
 composer.listeners.input();
 claim.resolve({profile:"messages-professor-review-v1",messages_origin:token,text:"Email my professor."});
 await pending;
 process.stdout.write(JSON.stringify({calls,value:composer.value,text:p.get("chat-transcript").textContent}));
""")
        self.assertEqual(result['calls'], [
            {'messages_professor': 'claim'},
            {'messages_professor': 'release', 'messages_origin': 'a' * 32},
        ])
        self.assertEqual(result['value'], 'My new draft')
        self.assertNotIn('Email my professor.', result['text'])


    def test_professor_recovery_rechecks_origin_again_after_setup_changes(self):
        row = self.run_script(r"""
 const calls=[], origin="a".repeat(32), response=deferred(), started=deferred();
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request);
   if(calls.length===1) { started.resolve(); return response.promise; }
   return {current:true};
 }}}},"canvas gmail");
 await p.get("skip-account-setup").listeners.click();
 p.run('offerProfessorDraftRecovery(addEntry("chat-assistant","Local review","", ""), chatTicket,"Office hours","Could we meet?",{smsOrigin:{messagesOrigin:"'+origin+'"}})');
 const transcript=p.get("chat-transcript"), walk=n=>[n,...n.children.flatMap(walk)];
 const recover=walk(transcript).find(n=>n.textContent==="Reuse wording in a new local draft");
 const pending=recover.listeners.click();
 await started.promise;
 await p.get("open-account-setup").listeners.click();
 await p.get("skip-account-setup").listeners.click();
 response.resolve({current:true});
 await pending;
 const oldCourse=p.run('pendingProfessorCourse?.wording ?? null'), before=transcript.textContent;
 if(oldCourse===null)await recover.listeners.click();
 process.stdout.write(JSON.stringify({oldCourse,before,calls,course:p.run('pendingProfessorCourse?.wording ?? null')}));
""")
        review = {'messages_professor': 'check', 'messages_origin': 'a' * 32}
        self.assertIsNone(row['oldCourse'])
        self.assertIn('Check the Apple Messages request again after changing account setup.', row['before'])
        self.assertEqual(row['calls'], [review, review])
        self.assertEqual(row['course'], 'Could we meet?')

    def test_set_aside_professor_rechecks_origin_again_after_setup_changes(self):
        row = self.run_script(r"""
 const calls=[], origin="a".repeat(32), response=deferred(), started=deferred();
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request);
   if(calls.length===1) { started.resolve(); return response.promise; }
   return {current:true};
 }}}},"canvas gmail");
 await p.get("skip-account-setup").listeners.click();
 p.run('offerSetAsideProfessorWording({subject:"Office hours",body:"Could we meet?"},{messagesOrigin:"'+origin+'"})');
 const transcript=p.get("chat-transcript"), walk=n=>[n,...n.children.flatMap(walk)];
 const recover=walk(transcript).find(n=>n.textContent==="Resume set-aside professor wording");
 const pending=recover.listeners.click();
 await started.promise;
 await p.get("open-account-setup").listeners.click();
 await p.get("skip-account-setup").listeners.click();
 response.resolve({current:true});
 await pending;
 const oldCourse=p.run('pendingProfessorCourse?.wording ?? null'), before=transcript.textContent;
 if(oldCourse===null)await recover.listeners.click();
 process.stdout.write(JSON.stringify({oldCourse,before,calls,course:p.run('pendingProfessorCourse?.wording ?? null')}));
""")
        review = {'messages_professor': 'check', 'messages_origin': 'a' * 32}
        self.assertIsNone(row['oldCourse'])
        self.assertIn('Check the Apple Messages request again after changing account setup.', row['before'])
        self.assertEqual(row['calls'], [review, review])
        self.assertEqual(row['course'], 'Could we meet?')

    def test_messages_professor_old_lookup_cannot_open_a_fallback_after_setup(self):
        rows = self.run_script(r"""
 const rows=[];
 for (const label of ["Try another course","Review selected browser text instead"]) {
 for (const during of [false,true]) {
   const calls=[], started=deferred(), held=deferred(), token="a".repeat(32);
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){calls.push(q);if(during && q.messages_professor==="check"){started.resolve();return held.promise;}return {current:true,released:true};}}}},"canvas gmail");
   await p.get("skip-account-setup").listeners.click();
   p.run(`const generation=accountSetupGeneration;
     pendingProfessorLookup={ticket:chatTicket,controls:new Set(),smsOrigin:{messagesOrigin:"${token}"},
       setupChanged:()=>generation!==accountSetupGeneration,
       releaseStaleLookup:async()=>{retireProfessorLookup();await releaseCanceledMessagesProfessorReview("${token}");}};
     const fixtureCard=addEntry("chat-assistant","Instructor choices","","");
     offerProfessorBrowserFallback(fixtureCard,chatTicket);
     offerProfessorCourseRetry(fixtureCard,chatTicket,"Draft wording",true,"Subject");`);
   const walk=n=>[n,...n.children.flatMap(walk)];
   const button=walk(p.get("chat-transcript")).find(n=>n.textContent===label);
   const change=async()=>{
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
   };
   if(!during) await change();
   const pending=button.listeners.click();
   if(during){await started.promise;await change();held.resolve({current:true});}
   await pending;
   rows.push({label,during,calls,course:p.run("Boolean(pendingProfessorCourse)"),commands:p.calls.map(q=>q.cmd)});
 }
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(label=row['label'], during=row['during']):
                release = {'messages_professor': 'release', 'messages_origin': 'a' * 32}
                self.assertEqual(row['calls'], ([dict(release, messages_professor='check')] if row['during'] else []) + [release])
                self.assertFalse(row['course'])
                self.assertEqual(row['commands'], ['model-status'])

    def test_messages_professor_course_prompt_does_not_cross_setup_change(self):
        rows = self.run_script(r"""
 const rows=[];
 for (const mode of ["current","stale","in-flight"]) {
   const calls=[], held=deferred(), started=deferred();
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(q.messages_professor==="check" && mode==="in-flight" && calls.length===1){started.resolve();return held.promise;}
     if(q.messages_professor==="check")return {current:true};
     return {released:true};
   }}}},"canvas gmail");
   await p.get("skip-account-setup").listeners.click();
   p.run('askProfessorCourse("Synthetic wording",true,"Subject",{messagesOrigin:"'+"a".repeat(32)+'"})');
   const change=async()=>{
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
   };
   if(mode==="stale") await change();
   p.get("chat-text").value="Course: ACCT";
   const pending=p.run("sendChat({preventDefault(){}})");
   if(mode==="in-flight"){await started.promise;await change();held.resolve({current:true});}
   await pending;
   rows.push({mode,calls,coursePending:p.run("Boolean(pendingProfessorCourse)")});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertTrue(any('course_clue' in request for request in rows[0]['calls']))
        check = {'messages_professor': 'check', 'messages_origin': 'a' * 32}
        release = dict(check, messages_professor='release')
        self.assertEqual(rows[1]['calls'], [release])
        self.assertEqual(rows[2]['calls'], [check, release])
        self.assertFalse(any(row['coursePending'] for row in rows))

    def test_messages_professor_requires_fresh_recipient_after_setup_changes(self):
        row = self.run_script(r"""
 const calls=[], token="a".repeat(32), school="https://school.example.test";
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request);
   if(request.messages_professor==="claim")
     return {profile:"messages-professor-review-v1",messages_origin:token,text:"Email my ACCT professor."};
   if(request.messages_professor==="check")return {current:true};
   if(request.messages_professor==="release")return {released:true};
   if(request.course_clue)return {profile:"canvas-discover-courses-v1",course_clue:"ACCT",origin:school,
     coverage_complete:false,matches:[{course_id:"82",code:"ACCT 2301",name:"Accounting"}]};
   if(request.syllabus_course_id)return {profile:"canvas-discover-syllabus-v1",origin:school,
     course_id:"82",contacts:[],resource_sha256:"e".repeat(64),draft_ticket:"c".repeat(32),
     teachers:[{name:"Instructor",address:"teacher@example.test",section_id:"3"}],student_sections:["3"]};
 }}}},"canvas messages-professor");
 await p.get("chat-messages-professor").listeners.click();
 const walk=n=>[n,...n.children.flatMap(walk)];
 const transcript=p.get("chat-transcript");
 const click=label=>walk(transcript).find(n=>n.textContent===label && n.listeners.click).listeners.click();
 await click("ACCT 2301 · Accounting");
 await p.get("open-account-setup").listeners.click();
 await p.get("skip-account-setup").listeners.click();
 const before=calls.length;
 await click("Draft to Instructor <teacher@example.test> · Section 3");
 process.stdout.write(JSON.stringify({calls:calls.slice(before),text:transcript.textContent}));
""")
        self.assertEqual(row['calls'], [
            {'messages_professor': 'release', 'messages_origin': 'a' * 32},
        ])
        self.assertNotIn('Email draft', row['text'])

    def test_open_messages_professor_draft_refuses_review_after_setup_changes(self):
        row = self.run_script(r"""
 const calls=[], token="a".repeat(32), school="https://school.example.test";
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request);
   if(request.messages_professor==="claim")
     return {profile:"messages-professor-review-v1",messages_origin:token,text:"Email my ACCT professor that I missed class."};
   if(request.messages_professor==="check")return {current:true};
   if(request.messages_professor==="release")return {released:true};
   if(request.course_clue)return {profile:"canvas-discover-courses-v1",course_clue:"ACCT",origin:school,
     coverage_complete:false,matches:[{course_id:"82",code:"ACCT 2301",name:"Accounting"}]};
   if(request.syllabus_course_id)return {profile:"canvas-discover-syllabus-v1",origin:school,
     course_id:"82",contacts:[],resource_sha256:"e".repeat(64),draft_ticket:"c".repeat(32),
     teachers:[{name:"Instructor",address:"teacher@example.test",section_id:"3"}],student_sections:["3"]};
 }}}},"canvas messages-professor");
 await p.get("chat-messages-professor").listeners.click();
 const walk=n=>[n,...n.children.flatMap(walk)];
 const transcript=p.get("chat-transcript");
 const click=label=>walk(transcript).find(n=>n.textContent===label && n.listeners.click).listeners.click();
 await click("ACCT 2301 · Accounting");
 await click("Draft to Instructor <teacher@example.test> · Section 3");
 await p.get("open-account-setup").listeners.click();
 await p.get("skip-account-setup").listeners.click();
 const before=calls.length;
 await click("Review local draft");
 process.stdout.write(JSON.stringify({calls:calls.slice(before),text:transcript.textContent}));
""")
        self.assertEqual(row['calls'], [
            {'messages_professor': 'release', 'messages_origin': 'a' * 32},
        ])
        self.assertIn('Email draft', row['text'])

    def test_messages_professor_draft_signoff_refuses_old_setup(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const mode of ["current","stale","in-flight"]) {
 const held=deferred(), entered=deferred();
 const calls=[], token="a".repeat(32), school="https://school.example.test";
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request);
   if(request.messages_professor==="claim")
     return {profile:"messages-professor-review-v1",messages_origin:token,text:"Email my ACCT professor that I missed class."};
   if(request.messages_professor==="check")return {current:true};
   if(request.messages_professor==="release")return {released:true};
   if(request.course_clue)return {profile:"canvas-discover-courses-v1",course_clue:"ACCT",origin:school,
     coverage_complete:false,matches:[{course_id:"82",code:"ACCT 2301",name:"Accounting"}]};
   if(request.syllabus_course_id)return {profile:"canvas-discover-syllabus-v1",origin:school,
     course_id:"82",contacts:[],resource_sha256:"e".repeat(64),draft_ticket:"c".repeat(32),
     teachers:[{name:"Instructor",address:"teacher@example.test",section_id:"3"}],student_sections:["3"]};
 }}}},"canvas messages-professor");
 await p.get("chat-messages-professor").listeners.click();
 const walk=n=>[n,...n.children.flatMap(walk)];
 const transcript=p.get("chat-transcript");
 const click=label=>walk(transcript).find(n=>n.textContent===label && n.listeners.click).listeners.click();
 await click("ACCT 2301 · Accounting");
 await click("Draft to Instructor <teacher@example.test> · Section 3");
 const change=async()=>{
   await p.get("open-account-setup").listeners.click();
   await p.get("skip-account-setup").listeners.click();
 };
 const record={status:"professor-signoff",id:"f97658ea-a69f-461e-8b27-490f68db42a5",
   store_epoch:"58da4d77-4ee0-424a-b1f3-67703d523be9",text:"Best, Synthetic"};
 p.handlers["professor-email-signoff"]=()=>{
   if(mode==="in-flight"){entered.resolve();return held.promise;}
   return record;
 };
 if(mode==="stale") await change();
 const before=calls.length;
 const pending=click("Review saved professor email sign-off");
 if(mode==="in-flight"){await entered.promise;await change();held.resolve(record);}
 await pending;
 rows.push({mode,calls:calls.slice(before),commands:p.calls.map(q=>q.cmd),text:transcript.textContent});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        check = {'messages_professor': 'check', 'messages_origin': 'a' * 32}
        release = dict(check, messages_professor='release')
        for row in rows:
            mode = row['mode']
            self.assertEqual(row['calls'], {'current': [check, check], 'stale': [release],
                                           'in-flight': [check, release]}[mode])
            self.assertEqual('professor-email-signoff' in row['commands'], mode != 'stale')
            self.assertEqual('Saved sign-off · Best, Synthetic' in row['text'], mode == 'current')

    def test_stale_messages_professor_draft_cannot_change_course(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const mode of ["current","typed-stale","button-stale"]) {
 const calls=[], token="a".repeat(32), school="https://school.example.test";
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request);
   if(request.messages_professor==="claim")
     return {profile:"messages-professor-review-v1",messages_origin:token,text:"Email my ACCT professor that I missed class."};
   if(request.messages_professor==="check")return {current:true};
   if(request.messages_professor==="release")return {released:true};
   if(request.course_clue)return {profile:"canvas-discover-courses-v1",course_clue:"ACCT",origin:school,
     coverage_complete:false,matches:[{course_id:"82",code:"ACCT 2301",name:"Accounting"}]};
   if(request.syllabus_course_id)return {profile:"canvas-discover-syllabus-v1",origin:school,
     course_id:"82",contacts:[],resource_sha256:"e".repeat(64),draft_ticket:"c".repeat(32),
     teachers:[{name:"Instructor",address:"teacher@example.test",section_id:"3"}],student_sections:["3"]};
 }}}},"canvas messages-professor");
 await p.get("chat-messages-professor").listeners.click();
 const walk=n=>[n,...n.children.flatMap(walk)];
 const transcript=p.get("chat-transcript");
 const click=label=>walk(transcript).find(n=>n.textContent===label && n.listeners.click).listeners.click();
 await click("ACCT 2301 · Accounting");
 await click("Draft to Instructor <teacher@example.test> · Section 3");
 if(mode!=="current"){
   await p.get("open-account-setup").listeners.click();
   await p.get("skip-account-setup").listeners.click();
 }
 const before=calls.length;
 if(mode==="typed-stale"){
   p.get("chat-text").value="Choose another course and keep wording";
   await p.run("sendChat({preventDefault(){}})");
 } else await click("Choose another course and keep wording");
 rows.push({mode,calls:calls.slice(before),course:p.run("pendingProfessorCourse?.wording || null")});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(rows[0]['course'], 'I missed class.')
        for row in rows[1:]:
            self.assertIsNone(row['course'])
            self.assertEqual(row['calls'], [{'messages_professor': 'release', 'messages_origin': 'a' * 32}])

    def test_messages_professor_refuses_stale_syllabus_file_details(self):
        row = self.run_script(r"""
 const calls=[], started=deferred(), response=deferred(), token="a".repeat(32), school="https://school.example.test";
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request);
   if(request.messages_professor==="claim")
     return {profile:"messages-professor-review-v1",messages_origin:token,text:"Email my ACCT professor that I missed class."};
   if(request.messages_professor==="check")return {current:true};
   if(request.messages_professor==="release")return {released:true};
   if(request.course_clue)return {profile:"canvas-discover-courses-v1",course_clue:"ACCT",origin:school,
     coverage_complete:false,matches:[{course_id:"82",code:"ACCT 2301",name:"Accounting"}]};
   if(request.file_ticket) { started.resolve(); return response.promise; }
   if(request.syllabus_course_id)return {profile:"canvas-discover-syllabus-v1",origin:school,
     course_id:"82",contacts:[],file_ticket:"f".repeat(32),file_references:["11"],resource_sha256:"e".repeat(64),draft_ticket:"c".repeat(32),
     teachers:[{name:"Instructor",address:"teacher@example.test",section_id:"3"}],student_sections:["3"]};
 }}}},"canvas messages-professor");
 await p.get("chat-messages-professor").listeners.click();
 const walk=n=>[n,...n.children.flatMap(walk)];
 const transcript=p.get("chat-transcript");
 const click=label=>walk(transcript).find(n=>n.textContent===label && n.listeners.click).listeners.click();
 await click("ACCT 2301 · Accounting");
 const pending=click("Review file 11");
 await started.promise;
 await p.get("open-account-setup").listeners.click();
 await p.get("skip-account-setup").listeners.click();
 const before=calls.length;
 response.resolve({profile:"canvas-syllabus-file-metadata-v1",origin:school,
   course_id:"82",file_id:"11",bytes_admitted:false,pdf_bytes_verified:false,display_name:"Old file metadata",
   declared_mime:"application/pdf",declared_size:100,access:"available",destination:{host:"school.example.test"}});
 await pending;
 process.stdout.write(JSON.stringify({calls:calls.slice(before),text:transcript.textContent}));
""")
        self.assertEqual(row['calls'], [
            {'messages_professor': 'release', 'messages_origin': 'a' * 32},
        ])
        self.assertNotIn('Old file metadata', row['text'])

    def test_messages_professor_discards_instructor_refresh_after_setup_changes(self):
        rows = self.run_script(r"""
 const rows=[];
 for (const mode of ["in-flight","stale-card","new-recipient"]) {
 const waiting=deferred(), started=deferred();
 const calls=[], token="a".repeat(32), school="https://school.example.test";
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request);
   if(request.messages_professor==="claim")
     return {profile:"messages-professor-review-v1",messages_origin:token,text:"Email my ACCT professor that I missed class."};
   if(request.messages_professor==="check")return {current:true};
   if(request.messages_professor==="release")return {released:true};
   if(request.course_clue)return {profile:"canvas-discover-courses-v1",course_clue:"ACCT",origin:school,
     coverage_complete:false,matches:[{course_id:"82",code:"ACCT 2301",name:"Accounting"}]};
   if(request.refresh_professor_ticket) { started.resolve(); return waiting.promise; }
   if(request.syllabus_course_id)return {profile:"canvas-discover-syllabus-v1",origin:school,
     course_id:"82",contacts:[],resource_sha256:"e".repeat(64),draft_ticket:"c".repeat(32),
     teachers:[{name:"Instructor",address:"teacher@example.test",section_id:"3"}],student_sections:["3"]};
 }}}},"canvas messages-professor");
 await p.get("chat-messages-professor").listeners.click();
 const walk=n=>[n,...n.children.flatMap(walk)];
 const transcript=p.get("chat-transcript");
 const click=label=>walk(transcript).find(n=>n.textContent===label && n.listeners.click).listeners.click();
 await click("ACCT 2301 · Accounting");
 await click("Draft to Instructor <teacher@example.test> · Section 3");
 const change=async()=>{
   await p.get("open-account-setup").listeners.click();
   await p.get("skip-account-setup").listeners.click();
 };
 let before=calls.length;
 if (mode==="stale-card") {
   await change();
   await click("Refresh Canvas instructor records");
 } else {
 const refresh=click("Refresh Canvas instructor records");
 await started.promise;
 if (mode==="in-flight") await change();
 before=calls.length;
 waiting.resolve({profile:"canvas-discover-syllabus-v1",origin:school,
   course_id:"82",contacts:[],resource_sha256:"e".repeat(64),draft_ticket:"d".repeat(32),
   teachers:[{name:"Prior setup teacher",address:"old@example.test",section_id:"3"}],student_sections:["3"]});
 await refresh;
 if (mode==="new-recipient") {
   before=calls.length;
   await change();
   await click("Draft to Prior setup teacher <old@example.test> · Section 3");
 }
 }
 rows.push({mode,calls:calls.slice(before),text:transcript.textContent});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(mode=row['mode']):
                self.assertEqual(row['calls'], [
                    {'messages_professor': 'release', 'messages_origin': 'a' * 32},
                ])
                self.assertEqual('Prior setup teacher' in row['text'], row['mode'] == 'new-recipient')

    def test_stale_messages_professor_draft_refuses_canvas_status(self):
        row = self.run_script(r"""
 const calls=[], token="a".repeat(32), school="https://school.example.test";
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request);
   if(request.messages_professor==="claim")
     return {profile:"messages-professor-review-v1",messages_origin:token,text:"Email my ACCT professor that I missed class."};
   if(request.messages_professor==="check")return {current:true};
   if(request.messages_professor==="release")return {released:true};
   if(request.course_clue)return {profile:"canvas-discover-courses-v1",course_clue:"ACCT",origin:school,
     coverage_complete:false,matches:[{course_id:"82",code:"ACCT 2301",name:"Accounting"}]};
   if(request.syllabus_course_id)return {profile:"canvas-discover-syllabus-v1",origin:school,
     course_id:"82",contacts:[],resource_sha256:"e".repeat(64),draft_ticket:"c".repeat(32),
     teachers:[{name:"Instructor",address:"teacher@example.test",section_id:"3"}],student_sections:["3"]};
 }}}},"canvas messages-professor");
 await p.get("chat-messages-professor").listeners.click();
 const walk=n=>[n,...n.children.flatMap(walk)];
 const transcript=p.get("chat-transcript");
 const click=label=>walk(transcript).find(n=>n.textContent===label && n.listeners.click).listeners.click();
 await click("ACCT 2301 · Accounting");
 await click("Draft to Instructor <teacher@example.test> · Section 3");
 await p.get("open-account-setup").listeners.click();
 await p.get("skip-account-setup").listeners.click();
 const before=calls.length;
 p.get("chat-text").value="Check Canvas status";
 await p.run("sendChat({preventDefault(){}})");
 process.stdout.write(JSON.stringify({calls:calls.slice(before),text:transcript.textContent}));
""")
        self.assertEqual(row['calls'], [
            {'messages_professor': 'release', 'messages_origin': 'a' * 32},
        ])
        self.assertIn('Email draft', row['text'])

    def test_messages_professor_sender_status_requires_current_setup(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const mode of ["current","before-status","during-status","during-origin","during-final-origin"]) {
 const entered=deferred(), held=deferred();
 let checking=false, statusRequested=false;
 const calls=[], token="a".repeat(32), school="https://school.example.test";
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request);
   if(request.messages_professor==="claim")
     return {profile:"messages-professor-review-v1",messages_origin:token,text:"Send an email to my ACCT professor that I missed class."};
   if(request.messages_professor==="check"){
     if(checking && (mode==="during-origin" || (mode==="during-final-origin" && statusRequested))){checking=false;entered.resolve();return held.promise;}
     return {current:true};
   }
   if(request.gmail_action==="status"){
     statusRequested=true;
     if(mode==="during-status"){entered.resolve();return held.promise;}
     return {profile:"canvas-connection-message-v1",message:"Synthetic sender status"};
   }
   if(request.messages_professor==="release")return {released:true};
   if(request.course_clue)return {profile:"canvas-discover-courses-v1",course_clue:"ACCT",origin:school,
     coverage_complete:false,matches:[{course_id:"82",code:"ACCT 2301",name:"Accounting"}]};
   if(request.syllabus_course_id)return {profile:"canvas-discover-syllabus-v1",origin:school,
     course_id:"82",contacts:[],resource_sha256:"e".repeat(64),draft_ticket:"c".repeat(32),
     teachers:[{name:"Instructor",address:"teacher@example.test",section_id:"3"}],student_sections:["3"]};
 }}}},"canvas gmail messages-professor");
 await p.get("chat-messages-professor").listeners.click();
 const walk=n=>[n,...n.children.flatMap(walk)];
 const transcript=p.get("chat-transcript");
 const click=label=>walk(transcript).find(n=>n.textContent===label && n.listeners.click).listeners.click();
 await click("ACCT 2301 · Accounting");
 await click("Draft to Instructor <teacher@example.test> · Section 3");
 const change=async()=>{
   await p.get("open-account-setup").listeners.click();
   await p.get("skip-account-setup").listeners.click();
 };
 if(mode==="before-status") await change();
 const before=calls.length;
 checking=true;
 const pending=click("Check Gmail sending address");
 if(mode.startsWith("during")){
   await entered.promise;
   await change();
   held.resolve(mode!=="during-status"?{current:true}:{profile:"canvas-connection-message-v1",message:"Synthetic sender status"});
 }
 await pending;
 rows.push({mode,calls:calls.slice(before),text:transcript.textContent});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        check = {'messages_professor': 'check', 'messages_origin': 'a' * 32}
        release = dict(check, messages_professor='release')
        status = {'gmail_action': 'status'}
        expected = {'current': [check, status, check], 'before-status': [release],
                    'during-status': [check, status, release], 'during-origin': [check, release],
                    'during-final-origin': [check, status, check, release]}
        for row in rows:
            with self.subTest(mode=row['mode']):
                self.assertEqual(row['calls'], expected[row['mode']])
                self.assertEqual('Synthetic sender status' in row['text'], row['mode'] == 'current')

    def test_open_messages_professor_draft_refuses_calendar_read_after_setup_changes(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const during of [false,true]) {
 const calls=[], token="a".repeat(32), school="https://school.example.test";
 const entered=deferred(), held=deferred();
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request);
   if(request.messages_professor==="claim")
     return {profile:"messages-professor-review-v1",messages_origin:token,text:"Email my ACCT professor that I missed class."};
   if(request.messages_professor==="check")return {current:true};
   if(request.messages_professor==="release")return {released:true};
   if(request.calendar_day){entered.resolve();return held.promise;}
   if(request.course_clue)return {profile:"canvas-discover-courses-v1",course_clue:"ACCT",origin:school,
     coverage_complete:false,matches:[{course_id:"82",code:"ACCT 2301",name:"Accounting"}]};
   if(request.syllabus_course_id)return {profile:"canvas-discover-syllabus-v1",origin:school,
     course_id:"82",contacts:[],resource_sha256:"e".repeat(64),draft_ticket:"c".repeat(32),
     teachers:[{name:"Instructor",address:"teacher@example.test",section_id:"3"}],student_sections:["3"]};
 }}}},"canvas messages-professor");
 await p.get("chat-messages-professor").listeners.click();
 const walk=n=>[n,...n.children.flatMap(walk)];
 const transcript=p.get("chat-transcript");
 const click=label=>walk(transcript).find(n=>n.textContent===label && n.listeners.click).listeners.click();
 await click("ACCT 2301 · Accounting");
 await click("Draft to Instructor <teacher@example.test> · Section 3");
 const before=calls.length;
 const day=walk(transcript).find(n=>n.type==="date");
 day.value="2030-03-10";
 let pending;
 if(during){pending=click("Check course calendar");await entered.promise;}
 await p.get("open-account-setup").listeners.click();
 await p.get("skip-account-setup").listeners.click();
 if(during){held.resolve({status:"stale-result"});await pending;}
 else await click("Check course calendar");
 rows.push({calls:calls.slice(before),text:transcript.textContent});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        release = {'messages_professor': 'release', 'messages_origin': 'a' * 32}
        self.assertEqual(rows[0]['calls'], [release])
        self.assertEqual(rows[1]['calls'], [
            {'messages_professor': 'check', 'messages_origin': 'a' * 32},
            {'draft_ticket': 'c' * 32, 'calendar_day': '2030-03-10', 'teacher_index': 0},
            release,
        ])
        for row in rows:
            self.assertIn('This draft is no longer active.', row['text'])

    def test_messages_draft_releases_claim_when_setup_changes_during_origin_check(self):
        rows = self.run_script(r"""
 const rows=[];
 for (const result of ["current","stale","unavailable"]) {
 const calls=[], token="a".repeat(32), school="https://school.example.test";
 const held=deferred(), entered=deferred();
 let reviewing=false;
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request);
   if(request.messages_professor==="claim")
     return {profile:"messages-professor-review-v1",messages_origin:token,text:"Email my ACCT professor that I missed class."};
   if(request.messages_professor==="check"){
     if(reviewing){entered.resolve();return held.promise;}
     return {current:true};
   }
   if(request.messages_professor==="release")return {released:true};
   if(request.course_clue)return {profile:"canvas-discover-courses-v1",course_clue:"ACCT",origin:school,
     coverage_complete:false,matches:[{course_id:"82",code:"ACCT 2301",name:"Accounting"}]};
   if(request.syllabus_course_id)return {profile:"canvas-discover-syllabus-v1",origin:school,
     course_id:"82",contacts:[],resource_sha256:"e".repeat(64),draft_ticket:"c".repeat(32),
     teachers:[{name:"Instructor",address:"teacher@example.test",section_id:"3"}],student_sections:["3"]};
 }}}},"canvas messages-professor");
 await p.get("chat-messages-professor").listeners.click();
 const walk=n=>[n,...n.children.flatMap(walk)];
 const transcript=p.get("chat-transcript");
 const click=label=>walk(transcript).find(n=>n.textContent===label && n.listeners.click).listeners.click();
 await click("ACCT 2301 · Accounting");
 await click("Draft to Instructor <teacher@example.test> · Section 3");
 reviewing=true;
 const before=calls.length;
 const pending=click("Review local draft");
 await entered.promise;
 await p.get("open-account-setup").listeners.click();
 await p.get("skip-account-setup").listeners.click();
 if(result==="unavailable") held.resolve(Promise.reject(new Error("bridge unavailable")));
 else held.resolve({current:result==="current"});
 await pending;
 rows.push({calls:calls.slice(before),text:transcript.textContent});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 3)
        for row in rows:
            self.assertEqual(row['calls'], [
                {'messages_professor': 'check', 'messages_origin': 'a' * 32},
                {'messages_professor': 'release', 'messages_origin': 'a' * 32},
            ])
            self.assertIn('Email draft', row['text'])

    def test_late_messages_local_draft_releases_claim_without_exposing_old_recipient(self):
        rows = self.run_script(r"""
 const rows=[];
 for (const result of ["current","setup","released","during-final-check","bridge-error"]) {
 const calls=[], token="a".repeat(32), school="https://school.example.test";
 const held=deferred(), entered=deferred();
 let draftRequest, returned=false;
 const finalStarted=deferred(), finalResult=deferred();
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request);
   if(request.messages_professor==="claim")
     return {profile:"messages-professor-review-v1",messages_origin:token,text:"Draft an email to my ACCT professor that I missed class."};
   if(request.messages_professor==="check"){
     if(returned && result==="during-final-check"){finalStarted.resolve();return finalResult.promise;}
     return {current:true};
   }
   if(request.draft_ticket){if(!request.draft_local_only)throw Error("expected local draft"); draftRequest=request;entered.resolve();return held.promise;}
   if(request.messages_professor==="release")return {released:true};
   if(request.course_clue)return {profile:"canvas-discover-courses-v1",course_clue:"ACCT",origin:school,
     coverage_complete:false,matches:[{course_id:"82",code:"ACCT 2301",name:"Accounting"}]};
   if(request.syllabus_course_id)return {profile:"canvas-discover-syllabus-v1",origin:school,
     course_id:"82",contacts:[],resource_sha256:"e".repeat(64),draft_ticket:"c".repeat(32),
     teachers:[{name:"Instructor",address:"teacher@example.test",section_id:"3"}],student_sections:["3"]};
 }}}},"canvas messages-professor");
 await p.get("chat-messages-professor").listeners.click();
 const walk=n=>[n,...n.children.flatMap(walk)];
 const transcript=p.get("chat-transcript");
 const click=label=>walk(transcript).find(n=>n.textContent===label && n.listeners.click).listeners.click();
 await click("ACCT 2301 · Accounting");
 await click("Draft to Instructor <teacher@example.test> · Section 3");
 const before=calls.length;
 const pending=click("Review local draft");
 await entered.promise;
 const change=async()=>{
   await p.get("open-account-setup").listeners.click();
   await p.get("skip-account-setup").listeners.click();
 };
 if(["setup","released","bridge-error"].includes(result))await change();
 returned=true;
 if(result==="bridge-error")held.resolve(Promise.reject(Error("bridge unavailable")));
 else held.resolve({profile:"canvas-local-professor-draft-v1",to:"teacher@example.test",
   subject:draftRequest.message_subject,body:draftRequest.message_body,course_id:"82",
   ...(result==="released"?{messages_claim_released:true}:{})});
 if(result==="during-final-check"){
   await finalStarted.promise;
   await change();
   finalResult.resolve({current:true});
 }
 await pending;
 rows.push({result,calls:calls.slice(before),text:transcript.textContent});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(result=row['result']):
                self.assertEqual('Local email draft' in row['text'], row['result'] == 'current')
                releases = [request for request in row['calls'] if request.get('messages_professor') == 'release']
                self.assertEqual(releases, [] if row['result'] in ('current', 'released') else [
                    {'messages_professor': 'release', 'messages_origin': 'a' * 32},
                ])

    def test_messages_professor_releases_claim_after_setup_changes_during_canvas_read(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const stage of ["course","syllabus"]) {
 const calls=[], course=deferred(), entered=deferred(), token="a".repeat(32);
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request);
   if(request.messages_professor==="claim")
     return {profile:"messages-professor-review-v1",messages_origin:token,text:"Email my ACCT professor."};
   if(request.messages_professor==="check")return {current:true};
   if(request.messages_professor==="release")return {released:true};
   if(request.course_clue){
     if(stage==="course"){entered.resolve();return course.promise;}
     return {profile:"canvas-discover-courses-v1",course_clue:"ACCT",origin:"https://school.example.test",
       coverage_complete:false,matches:[{course_id:"82",code:"ACCT 2301",name:"Current account course"}]};
   }
   if(request.syllabus_course_id){entered.resolve();return course.promise;}
 }}}},"canvas messages-professor");
 let pending=p.get("chat-messages-professor").listeners.click();
 if(stage==="syllabus"){
   await pending;
   const walk=n=>[n,...n.children.flatMap(walk)];
   const choose=walk(p.get("chat-transcript")).find(n=>n.textContent==="ACCT 2301 · Current account course" && n.listeners.click);
   pending=choose.listeners.click();
 }
 await entered.promise;
 await p.get("open-account-setup").listeners.click();
 await p.get("skip-account-setup").listeners.click();
 course.resolve(stage==="syllabus" ? {profile:"canvas-discover-syllabus-v1",origin:"https://school.example.test",
   course_id:"82",contacts:[{address:"previous@example.test"}]} : {profile:"canvas-discover-courses-v1",course_clue:"ACCT",coverage_complete:false,
   matches:[{course_id:"82",code:"ACCT 2301",name:"Previous account course"}]});
 await pending;
 rows.push({calls,text:p.get("chat-transcript").textContent});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(rows[0]['calls'], [
            {'messages_professor': 'claim'},
            {'messages_professor': 'check', 'messages_origin': 'a' * 32},
            {'course_clue': 'ACCT', 'messages_origin': 'a' * 32},
            {'messages_professor': 'release', 'messages_origin': 'a' * 32},
        ])
        self.assertNotIn('Previous account course', rows[0]['text'])
        check = {'messages_professor': 'check', 'messages_origin': 'a' * 32}
        self.assertEqual(rows[1]['calls'], rows[0]['calls'][:-1] + [
            check, check, {'syllabus_course_id': '82', 'messages_origin': 'a' * 32},
            rows[0]['calls'][-1],
        ])
        self.assertNotIn('previous@example.test', rows[1]['text'])

    def test_first_calendar_read_distinguishes_setup_empty_and_incomplete(self):
        result = self.run_script(r"""
 const rows=[];
 for (const phase of ["disconnected","empty","partial"]) {
   const calls=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
     calls.push(request);
     if (request.calendar_action==="connect") return {profile:"calendar-connection-status-v1",
       phase:"awaiting-consent",message:"Finish Google Calendar sign-in in your browser."};
     if (phase==="disconnected") return {profile:"calendar-connection-status-v1",phase,
       message:"Google Calendar is disconnected."};
     return {profile:"calendar-primary-window-v1",candidates:[],calendar_zone:"UTC",
       usable_complete:phase==="empty",page_complete:phase==="empty",account_label:"reader@example.test"};
   }}}},"google-calendar");
   p.get("chat-text").value="What's on my Google Calendar?";
   await p.run("sendChat({preventDefault(){}})");
   const transcript=p.get("chat-transcript");
   const walk=n=>[n,...n.children.flatMap(walk)];
   const connect=walk(transcript).find(n=>n.textContent==="Connect Google Calendar" && n.listeners.click);
   const before=calls.slice();
   if (connect) await connect.listeners.click();
   rows.push({before,calls,text:transcript.textContent,connect:Boolean(connect)});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        disconnected, empty, partial = result
        self.assertEqual(disconnected['before'], [{'calendar_action': 'read'}])
        self.assertEqual(disconnected['calls'], [
            {'calendar_action': 'read'}, {'calendar_action': 'connect'},
        ])
        self.assertTrue(disconnected['connect'])
        self.assertIn('Google Calendar is disconnected', disconnected['text'])
        self.assertNotIn('No eligible events', disconnected['text'])
        self.assertFalse(empty['connect'])
        self.assertIn('No eligible events were returned.', empty['text'])
        self.assertFalse(partial['connect'])
        self.assertIn('Availability is unconfirmed', partial['text'])


    def test_dated_calendar_setup_preserves_date_and_waits_for_explicit_read(self):
        result = self.run_script(r"""
 const rows=[];
 for (const mode of ["current","cleared","setup","connect-setup"]) {
   const calls=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
     calls.push(request);
     const message={profile:"calendar-connection-status-v1",message:"Synthetic Calendar status"};
     if(request.calendar_action==="connect") return {...message,phase:"awaiting-consent"};
     if(request.calendar_action==="status") return {...message,phase:"connected"};
     return {...message,phase:"disconnected"};
   }}}},"google-calendar");
   const day=p.run('resolveGoogleCalendarDay("tomorrow")');
   p.get("chat-text").value="Could you please show my Google Calendar tomorrow?";
   await p.run("sendChat({preventDefault(){}})");
   const transcript=p.get("chat-transcript");
   const walk=n=>[n,...n.children.flatMap(walk)];
   const button=label=>walk(transcript).find(n=>n.textContent===label && n.listeners.click);
   if (mode==="connect-setup") {
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
     await button("Connect Google Calendar").listeners.click();
     rows.push({mode,day,calls,text:transcript.textContent});
     continue;
   }
   await button("Connect Google Calendar").listeners.click();
   await p.run("window.onFocus()");
   const read=button("Review Calendar for "+day);
   const before=calls.slice();
   if(mode==="cleared") await p.run("clearChat()");
   if(mode==="setup") {
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
   }
   await read.listeners.click();
   rows.push({mode,day,before,calls,text:transcript.textContent});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        active, cleared, setup, stale_connect = result
        for row in (active, cleared, setup):
            self.assertEqual(row['before'], [
                {'calendar_action': 'read-day', 'day': row['day']},
                {'calendar_action': 'connect'}, {'calendar_action': 'status'},
            ])
        self.assertEqual(active['calls'], active['before'] + [
            {'calendar_action': 'read-day', 'day': active['day']},
        ])
        self.assertEqual(cleared['calls'], cleared['before'] + [{'cancel': True}])

        self.assertEqual(setup['calls'], setup['before'])
        self.assertEqual(stale_connect['calls'], [
            {'calendar_action': 'read-day', 'day': stale_connect['day']},
        ])
        for row in (setup, stale_connect):
            self.assertIn('Request a fresh Calendar review after changing account setup.', row['text'])


    def test_gmail_preview_discards_headers_after_account_setup_changes(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const fromLabel of [false,true]) {
 const response=deferred(), entered=deferred();
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(){
   entered.resolve();
   return response.promise;
 }}}},"gmail gmail-inbox");
 await p.get("skip-account-setup").listeners.click();
 p.get("chat-text").value=fromLabel ? "Preview Gmail label: School" : "Preview my Gmail inbox";
 const pending=p.run("sendChat({preventDefault(){}})");
 await entered.promise;
 await p.get("open-account-setup").listeners.click();
 await p.get("skip-account-setup").listeners.click();
 response.resolve({profile:fromLabel ? "gmail-label-header-preview-v1" : "gmail-inbox-header-preview-v1",
   ...(fromLabel ? {label_name:"School"} : {}),account_label:"reader@example.test",
   rows:[{internal_date:"2030-01-01T00:00:00Z",from_header:"Previous account sender",subject_header:"Previous account subject"}],
   usable_complete:true});
 await pending;
 rows.push(p.get("chat-transcript").textContent);
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertNotIn('Previous account subject', row)

    def test_gmail_preview_cannot_filter_old_headers_after_setup_changes(self):
        text = self.run_script(r"""
 const response=deferred(), entered=deferred();
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(){
   entered.resolve();
   return response.promise;
 }}}},"gmail gmail-inbox");
 await p.get("skip-account-setup").listeners.click();
 p.get("chat-text").value="Preview my Gmail inbox";
 const pending=p.run("sendChat({preventDefault(){}})");
 await entered.promise;
 response.resolve({profile:"gmail-inbox-header-preview-v1",account_label:"reader@example.test",
   rows:[{internal_date:"2030-01-01T00:00:00Z",from_header:"Previous account sender",subject_header:"Previous account subject"}],
   usable_complete:true});
 await pending;
 await p.get("open-account-setup").listeners.click();
 await p.get("skip-account-setup").listeners.click();
 p.get("chat-text").value="Find in Gmail preview: Previous account subject";
 await p.run("sendChat({preventDefault(){}})");
 process.stdout.write(JSON.stringify(p.get("chat-transcript").textContent));
""")
        self.assertIn('Review a Gmail inbox or label preview first.', text)

    def test_first_gmail_inbox_preview_distinguishes_setup_empty_and_partial(self):
        result = self.run_script(r"""
 const rows=[];
 for(const mode of ["disconnected","stale","reopened","empty","partial"]) {
   const calls=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
     calls.push(request);
     if(request.inbox_action==="connect")return {profile:"inbox-connection-status-v1",
       phase:"awaiting-consent",message:"Finish inbox sign-in in your browser."};
     if(["disconnected","stale","reopened"].includes(mode))return {profile:"inbox-connection-status-v1",
       phase:"disconnected",message:"Gmail inbox is disconnected."};
     return {profile:"gmail-inbox-header-preview-v1",rows:[],account_label:"reader@example.test",
       usable_complete:mode==="empty"};
   }}}},"gmail gmail-inbox");
   p.get("chat-text").value="Preview my Gmail inbox";
   await p.run("sendChat({preventDefault(){}})");
   const transcript=p.get("chat-transcript"), walk=n=>[n,...n.children.flatMap(walk)];
   const connect=walk(transcript).find(n=>n.textContent==="Connect Gmail inbox" && n.listeners.click);
   const before=calls.slice();
   if(mode==="stale")await p.run('gmailInboxFromChat("status")');
   if(mode==="reopened"){
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
   }
   if(connect)await connect.listeners.click();
   rows.push({before,calls,text:transcript.textContent,connect:Boolean(connect)});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        disconnected, stale, reopened, empty, partial = result
        for row in result:
            self.assertEqual(row['before'], [{'inbox_action': 'read'}])
        self.assertEqual(disconnected['calls'], [
            {'inbox_action': 'read'}, {'inbox_action': 'connect'},
        ])
        self.assertEqual(stale['calls'], [{'inbox_action': 'read'}, {'inbox_action': 'status'}])
        self.assertEqual(reopened['calls'], [{'inbox_action': 'read'}])
        self.assertIn('Request a fresh Gmail preview after changing account setup.', reopened['text'])
        self.assertTrue(disconnected['connect'])
        self.assertNotIn('No headers', disconnected['text'])
        self.assertFalse(empty['connect'])
        self.assertIn('No headers were returned.', empty['text'])
        self.assertFalse(partial['connect'])
        self.assertIn('No headers were returned on this partial page.', partial['text'])


    def test_gmail_previews_require_actual_utc_receipt_times_in_newest_first_order(self):
        rows = self.run_script(r"""
 const rows=[], account="reader@example.test";
 for(const entry of ["chat","setup"])for(const mode of ["exact","tied","wrong-order","impossible","date-only","unknown-zone","suffix","response-extra","unsolicited-label"]){
   const first={internal_date:"2030-01-01T00:00:00.000002+00:00",from_header:"Fixture sender",subject_header:"First fixture subject"};
   const second={internal_date:"2030-01-01T00:00:00.000001Z",from_header:null,subject_header:"Second fixture subject"};
   if(mode==="tied")second.internal_date=first.internal_date;
   if(mode==="impossible")first.internal_date="2030-02-30T00:00:00Z";
   if(mode==="date-only")first.internal_date="2030-01-01";
   if(mode==="unknown-zone")first.internal_date="2030-01-01T00:00:00-00:00";
   if(mode==="suffix")first.internal_date+="\n";
   const calls=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(q.workspace_action==="status")return {phase:"connected",generation:3,email:account,
       requested_purposes:["gmail-inbox"],granted_purposes:["gmail-inbox"]};
     return {profile:"gmail-inbox-header-preview-v1",account_label:account,usable_complete:true,
       ...(mode==="response-extra"?{body:"Unapproved synthetic body"}:{}),
       ...(mode==="unsolicited-label"?{label_name:"Different folder"}:{}),
       rows:mode==="wrong-order"?[second,first]:[first,second]};
   }}}},entry==="setup"?"google-workspace workspace-gmail-inbox":"gmail-inbox");
   const say=async t=>{p.get("chat-text").value=t;await p.run("sendChat({preventDefault(){}})");};
   if(entry==="setup"){
     await p.get("setup-workspace-status").listeners.click();
     await p.get("setup-workspace-preview-inbox").listeners.click();
   } else {
     await p.get("skip-account-setup").listeners.click();
     await say("Preview my Gmail inbox");
     await say("Find in Gmail preview: fixture");
   }
   const text=entry==="setup"?p.get("setup-workspace-feedback").textContent:p.get("chat-transcript").textContent;
   rows.push({entry,mode,calls,text,busy:p.run("chatBusy")});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 18)
        for row in rows:
            with self.subTest(entry=row["entry"], mode=row["mode"]):
                valid = row["mode"] in ("exact", "tied")
                self.assertEqual("First fixture subject" in row["text"], valid)
                self.assertEqual("Second fixture subject" in row["text"], valid)
                if valid:
                    self.assertLess(row["text"].index("First fixture subject"), row["text"].index("Second fixture subject"))
                if row["entry"] == "setup":
                    self.assertEqual(row["calls"], [dict(workspace_action="status"),dict(workspace_action="preview-inbox",
                        workspace_account="reader@example.test",workspace_generation=3)])
                else:
                    self.assertEqual(row["calls"], [dict(inbox_action="read")])
                    self.assertEqual("Matching Gmail headers" in row["text"], valid)
                self.assertFalse(row["busy"])

    def test_gmail_header_preview_requires_exact_metadata(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const mode of ["exact","partial","oversize","lone-high","lone-low","body","bad-coverage"]){
   const header={internal_date:"2030-01-01T00:00:00Z",from_header:"Fixture sender",
     subject_header:"📚".repeat(100)};
   if(mode==="oversize")header.subject_header+="x";
   if(mode==="lone-high")header.subject_header="Malformed\uD800";
   if(mode==="lone-low")header.from_header="Malformed\uDC00";
   if(mode==="body")header.body="Unapproved message body";
   const calls=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     return {profile:"gmail-inbox-header-preview-v1",account_label:"reader@example.test",
       usable_complete:mode==="bad-coverage"?"false":mode!=="partial",rows:[header]};
   }}}},"gmail-inbox");
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   await say("Preview my Gmail inbox");
   const preview=p.run("Boolean(currentGmailHeaderPreview())");
   await say("Find in Gmail preview: Fixture");
   rows.push({mode,calls,preview,text:p.get("chat-transcript").textContent});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 7)
        for row in rows:
            with self.subTest(mode=row['mode']):
                exact = row['mode'] in ('exact', 'partial')
                self.assertEqual(row['calls'], [{'inbox_action':'read'}])
                self.assertEqual(row['preview'], exact)
                self.assertEqual('Fixture sender' in row['text'], exact)
                self.assertEqual('Matching Gmail headers' in row['text'], exact)
                self.assertNotIn('Malformed', row['text'])
                self.assertNotIn('Unapproved message body', row['text'])
                self.assertEqual('Partial inbox preview' in row['text'], row['mode'] == 'partial')

    def test_google_reader_browser_return_does_not_offer_old_review_after_setup_changes(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const gmail of [true,false]) {
 for(const mode of ["before-focus","during-status","during-connect"]) {
   const calls=[], pending=deferred(), statusStarted=deferred();
   const action=gmail ? "inbox_action" : "calendar_action";
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
     calls.push(request);
     const status={profile:gmail ? "inbox-connection-status-v1" : "calendar-connection-status-v1",message:"Synthetic reader status"};
     if(request[action]==="connect")
       return mode==="during-connect" ? pending.promise : {...status,phase:"awaiting-consent"};
     if(request[action]==="status") {
       statusStarted.resolve();
       return mode==="during-status" ? pending.promise : {...status,phase:"connected"};
     }
     return {...status,phase:"disconnected"};
   }}}},gmail ? "gmail gmail-inbox" : "google-calendar");
   const day=p.run('resolveGoogleCalendarDay("tomorrow")');
   p.get("chat-text").value=gmail ? "Preview Gmail label: Old label" : "Show my Google Calendar tomorrow";
   await p.run("sendChat({preventDefault(){}})");
   const transcript=p.get("chat-transcript"), walk=n=>[n,...n.children.flatMap(walk)];
   const button=label=>walk(transcript).find(n=>n.textContent===label && n.listeners.click);
   const change=async()=>{
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
   };
   const connect=button(gmail ? "Connect Gmail inbox" : "Connect Google Calendar").listeners.click();
   if(mode==="during-connect") {
     await change();
     pending.resolve({profile:gmail ? "inbox-connection-status-v1" : "calendar-connection-status-v1",phase:"awaiting-consent",message:"Old sign-in"});
   }
   await connect;
   if(mode==="before-focus") await change();
   const focus=p.run("window.onFocus()");
   if(mode==="during-status") {
     await statusStarted.promise;
     await change();
     pending.resolve({profile:gmail ? "inbox-connection-status-v1" : "calendar-connection-status-v1",phase:"connected",message:"Old account connected"});
   }
   await focus;
   rows.push({mode,gmail,day,calls,hasReview:Boolean(button(gmail ? "Review Gmail label “Old label”" : "Review Calendar for "+day)),text:transcript.textContent});
 }
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(mode=row['mode'], gmail=row['gmail']):
                action = 'inbox_action' if row['gmail'] else 'calendar_action'
                read = ({action: 'read-label', 'requested_label': 'Old label'} if row['gmail']
                        else {action: 'read-day', 'day': row['day']})
                expected = [read, {action: 'connect'}]
                if row['mode'] == 'during-status':
                    expected += [{action: 'status'}]
                self.assertEqual(row['calls'], expected)
                self.assertFalse(row['hasReview'])
                self.assertNotIn('Old sign-in', row['text'])
                self.assertNotIn('Old account connected', row['text'])


    def test_standalone_gmail_label_filter_survives_first_sign_in_and_stays_local(self):
        rows = self.run_script(r"""
 const rows=[],label="School / ACCT";
 for(const mode of ["current","manual","different","cleared","direct"]){
   const calls=[];
   let previews=0;
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     const status={profile:"inbox-connection-status-v1",message:"Synthetic inbox status"};
     if(q.inbox_action==="connect")return {...status,phase:"awaiting-consent"};
     if(q.inbox_action==="status")return {...status,phase:"connected"};
     if(q.inbox_action==="read-label"){
       if(++previews===1&&mode!=="direct")return {...status,phase:"disconnected"};
       return {profile:"gmail-label-header-preview-v1",account_label:"reader@example.test",
         label_name:mode==="different"?"Alternate":label,usable_complete:true,
         rows:[{internal_date:"2030-03-10T10:00:00Z",from_header:"Synthetic sender",subject_header:"Exam review"}]};
     }
     return null;
   }}}},"gmail gmail-inbox");
   p.get("account-setup").hidden=true;
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const button=label=>walk(chat).find(n=>n._text===label&&n.listeners.click);
   const send=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   await send("Find in my Gmail label “"+label+"”: Exam");
   if(mode!=="direct"){
     await button("Connect Gmail inbox").listeners.click();
     if(mode==="manual")await send("Check Gmail inbox status");
     else await p.run("window.onFocus()");
   }
   const before=calls.slice(),choice=button("Review Gmail label “"+label+"”");
   if(mode==="cleared")await p.run("clearChat()");
   await choice?.listeners.click();
   await choice?.listeners.click();
   rows.push({mode,before,calls,choice:!!choice,text:chat.textContent});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        read = {"inbox_action": "read-label", "requested_label": "School / ACCT"}
        for row in rows:
            with self.subTest(mode=row["mode"]):
                mode = row["mode"]
                self.assertEqual(row["choice"], mode != "direct")
                before = [read] if mode == "direct" else [read, {"inbox_action": "connect"}, {"inbox_action": "status"}]
                self.assertEqual(row["before"], before)
                after = [] if mode == "direct" else [{"cancel": True}] if mode == "cleared" else [read]
                self.assertEqual(row["calls"], before + after)
                self.assertEqual("Matching Gmail headers" in row["text"], mode in ("current", "manual", "direct"))
                self.assertEqual("without applying this filter" in row["text"], mode == "different")

    def test_browser_selection_pending_review_focuses_preview_without_saving(self):
        rows = self.run_script(r"""
 const rows=[],id="11111111-1111-4111-8111-111111111111",text="Synthetic selection contents";
 El.prototype.isConnected=true;
 El.prototype.focus=function(){this.focused=true;};
 for(const mode of ["current","cleared","canceled","expired"]){
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(){throw Error("native not expected");}}}},"browser-test");
   p.get("account-setup").hidden=true;
   p.handlers["browser-selection-pending-current"]=()=>({status:"browser-selection-preview",id,authority:"preview-only",
     packet:{version:1,kind:"browser-selection",authority:"read-only-source",page:"unverified",text,
       source:{url:"https://example.test/source"}}});
   p.handlers["browser-selection-cancel"]=()=>({status:"browser-selection-canceled"});
   p.run("globalThis.fixtureLive=true");
   await p.run('reviewBrowserSelection({consent:{origin:"https://example.test",generation:4},consentCurrent:()=>fixtureLive})');
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const find=(root,label)=>walk(root).find(n=>n._text===label);
   p.get("chat-pending-reviews").open=true;p.run("renderPendingChatReviewPanel()");
   const list=p.get("chat-pending-review-list"),jump=find(list,"Go to browser text preview"),quote=find(chat,text);
   const privateInPanel=list.textContent.includes(text)||list.textContent.includes("example.test");
   if(mode==="cleared")await p.run("clearChat()");
   if(mode==="canceled")await find(chat,"Cancel").listeners.click();
   if(mode==="expired"){p.run("fixtureLive=false");p.run("renderPendingChatReviewPanel()");}
   const before=p.calls.slice();
   jump?.listeners.click();
   rows.push({mode,jump:!!jump,focus:quote.focused===true,privateInPanel,before,calls:p.calls,
     listed:!!find(list,"Go to browser text preview")});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(mode=row["mode"]):
                self.assertTrue(row["jump"])
                self.assertFalse(row["privateInPanel"])
                self.assertEqual(row["focus"], row["mode"] == "current")
                self.assertEqual(row["listed"], row["mode"] == "current")
                self.assertEqual(row["before"], row["calls"])
                self.assertFalse(any(q["cmd"] == "browser-selection-confirm" for q in row["calls"]))

    def test_browser_expired_preview_closes_controls_without_request(self):
        rows = self.run_script(r"""
 const rows=[],origin="https://example.test",id="11111111-1111-4111-8111-111111111111";
 for(const mode of ["direct","readiness","early","replaced"]){
   const p=await boot(null,"browser-test");
   await p.get("skip-account-setup").listeners.click();
   p.run("globalThis.fixtureNow=1000;Date.now=()=>fixtureNow");
   p.handlers["browser-read-status"]=()=>({status:"browser-read-consent",scope:"selected-browser-text",
     authority:"local-consent-only",origin,phase:"active",generation:4,remaining_seconds:1});
   p.handlers["browser-read-preview-status"]=()=>({status:"browser-selection-readiness-v1",origin,generation:4,ready:true});
   p.handlers["browser-selection-pending-current"]=()=>({status:"browser-selection-preview",id,authority:"preview-only",
     packet:{version:1,kind:"browser-selection",authority:"read-only-source",page:"unverified",text:"Synthetic text",
       source:{url:origin+"/preview"}}});
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const find=(label)=>walk(chat).findLast(n=>n._text===label&&n.listeners.click);
   if(mode==="readiness"){
     p.get("chat-text").value="Show browser text permission";
     await p.run("sendChat({preventDefault(){}})");
     await p.timers.at(-1)();
     await find("Review waiting selection").listeners.click();
   } else await p.run("reviewBrowserSelection({recheckConsent:true})");
   const use=find("Use selected text"),cancel=find("Cancel");
   let timers=p.timers.slice();
   if(mode==="early"){
     p.run("fixtureNow=1750");
     const ticks=p.timers.splice(0);
     for(const tick of ticks)await tick();
     if(use.disabled||cancel.disabled)throw Error("The preview retired before the approved display interval ended");
     timers=p.timers.slice();
   }
   if(mode==="replaced"){
     p.run("fixtureNow=1500");
     await p.run("reviewBrowserSelection({recheckConsent:true})");
   }
   const before=p.calls.length;
   p.run("fixtureNow=2000");
   for(const tick of timers)await tick();
   const active=find("Use selected text"), disabled=use.disabled&&cancel.disabled;
   await use.listeners.click();
   await cancel.listeners.click();
   rows.push({mode,disabled,replacementEnabled:active!==use&&!active.disabled,
     expired:use.parent.textContent.includes("Browser preview permission ended"),
     laterRequests:p.calls.slice(before)});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(mode=row["mode"]):
                self.assertTrue(row["disabled"])
                self.assertEqual(row["replacementEnabled"], row["mode"] == "replaced")
                self.assertEqual(row["expired"], row["mode"] != "replaced")
                self.assertEqual(row["laterRequests"], [])

    def test_direct_browser_preview_pending_link_disappears_on_consent_deadline(self):
        result = self.run_script(r"""
 El.prototype.isConnected=true;
 El.prototype.focus=function(){this.focused=true;};
 const p=await boot(null,"browser-test");
 p.get("account-setup").hidden=true;
 p.run("globalThis.fixtureNow=1000;Date.now=()=>fixtureNow");
 p.handlers["browser-read-status"]=()=>({status:"browser-read-consent",scope:"selected-browser-text",
   authority:"local-consent-only",origin:"https://example.test",phase:"active",generation:4,remaining_seconds:1});
 p.handlers["browser-selection-pending-current"]=()=>({status:"browser-selection-preview",
   id:"11111111-1111-4111-8111-111111111111",authority:"preview-only",
   packet:{version:1,kind:"browser-selection",authority:"read-only-source",page:"unverified",text:"Synthetic text",
     source:{url:"https://example.test/preview"}}});
 await p.run("reviewBrowserSelection({recheckConsent:true})");
 p.get("chat-pending-reviews").open=true;p.run("renderPendingChatReviewPanel()");
 const list=p.get("chat-pending-review-list");
 const before=list.textContent, timers=p.timers.splice(0);
 p.run("fixtureNow=2000");
 for(const tick of timers)await tick();
 process.stdout.write(JSON.stringify({before,after:list.textContent,cmds:p.calls.map(q=>q.cmd)}));
""")
        self.assertIn("Go to browser text preview", result["before"])
        self.assertNotIn("Go to browser text preview", result["after"])
        self.assertEqual(result["cmds"], ["model-status", "browser-read-status", "browser-selection-pending-current"])

    def test_gmail_preview_pending_review_only_jumps_to_a_current_explicit_choice(self):
        rows = self.run_script(r"""
 const rows=[];
 El.prototype.isConnected=true;
 El.prototype.focus=function(){this.focused=true;};
 for(const mode of ["current","cleared","setup","replaced"]){
   const calls=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     const status={profile:"inbox-connection-status-v1",message:"Synthetic inbox status"};
     if(q.inbox_action==="connect")return {...status,phase:"awaiting-consent"};
     if(q.inbox_action==="status")return {...status,phase:"connected"};
     return {...status,phase:"disconnected"};
   }}}},"gmail-inbox");
   p.get("account-setup").hidden=true;
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const btn=(root,label)=>walk(root).find(n=>n._text===label&&n.listeners.click);
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   await say("Find in my Gmail label “Course work”: Exam");
   await btn(chat,"Connect Gmail inbox").listeners.click();
   await p.run("window.onFocus()");
   await say("Show pending chat reviews.");
   const described=chat.textContent.includes("Review the requested Gmail inbox preview.");
   const panel=p.get("chat-pending-reviews"),list=p.get("chat-pending-review-list");
   panel.open=true;p.run("renderPendingChatReviewPanel()");
   const jump=btn(list,"Go to Gmail preview"),preview=btn(chat,"Review Gmail label “Course work”");
   if(mode==="cleared")await p.run("clearChat()");
   if(mode==="setup")await p.get("open-account-setup").listeners.click();
   if(mode==="replaced")await say("Preview Gmail label: New label");
   const before=calls.slice();
   jump?.listeners.click();
   rows.push({mode,described,jump:!!jump,focus:preview.focused===true,before,calls,
     listed:!!btn(list,"Go to Gmail preview")});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(mode=row["mode"]):
                self.assertTrue(row["described"])
                self.assertTrue(row["jump"])
                self.assertEqual(row["focus"], row["mode"] == "current")
                self.assertEqual(row["listed"], row["mode"] == "current")
                self.assertEqual(row["before"], row["calls"])

    def test_calendar_pending_review_jumps_without_reading_and_retires_on_scope_changes(self):
        rows = self.run_script(r"""
 const rows=[];
 El.prototype.isConnected=true;
 El.prototype.focus=function(){this.focused=true;};
 for(const workspace of [false,true])for(const mode of ["current","changed","setup","cleared"]){
   const calls=[];
   let changed=false;
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(q.workspace_action==="status")return {phase:"connected",email:"reader@example.test",
       generation:changed?10:9,requested_purposes:["calendar-read"],granted_purposes:["calendar-read"]};
     const status={profile:"calendar-connection-status-v1",message:"Synthetic Calendar status"};
     if(q.calendar_action==="connect")return {...status,phase:"awaiting-consent"};
     if(q.calendar_action==="status")return {...status,phase:changed?"expired":"connected"};
     return {...status,phase:"disconnected"};
   }}}},workspace?"google-workspace workspace-calendar-read":"google-calendar");
   p.get("account-setup").hidden=true;
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const button=(root,label)=>walk(root).find(n=>n._text===label&&n.listeners.click);
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   await say("Show my Google Calendar tomorrow.");
   if(!workspace){
     await button(chat,"Connect Google Calendar").listeners.click();
     await p.run("window.onFocus()");
   }
   const preview=walk(chat).find(n=>n._text.startsWith("Review Calendar for ")&&n.listeners.click);
   const list=p.get("chat-pending-review-list");
   p.get("chat-pending-reviews").open=true;p.run("renderPendingChatReviewPanel()");
   const label=workspace?"Go to Workspace Calendar preview":"Go to Calendar preview",jump=button(list,label);
   if(mode==="setup")await p.get("open-account-setup").listeners.click();
   if(mode==="cleared")await p.run("clearChat()");
   if(mode==="changed"){changed=true;await say("Check Google Calendar status");}
   const before=calls.slice();
   jump?.listeners.click();
   rows.push({workspace,mode,hasPreview:!!preview,hadJump:!!jump,listed:!!button(list,label),
              focus:preview?.focused===true,before,calls});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(workspace=row["workspace"], mode=row["mode"]):
                self.assertTrue(row["hasPreview"])
                self.assertTrue(row["hadJump"])
                self.assertEqual(row["listed"], row["mode"] == "current")
                self.assertEqual(row["focus"], row["mode"] == "current")
                self.assertEqual(row["before"], row["calls"])

    def test_workspace_gmail_pending_review_retires_when_account_binding_changes(self):
        rows = self.run_script(r"""
 const rows=[];
 El.prototype.isConnected=true;
 El.prototype.focus=function(){this.focused=true;};
 for(const mode of ["current","changed","scope-lost","setup","expired"]){
   const calls=[];
   let changed=false;
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(q.workspace_action==="status")return {phase:"connected",
       email:changed&&mode==="changed"?"other@example.test":"reader@example.test",generation:changed?10:9,
       requested_purposes:["gmail-inbox","gmail-send"],
       granted_purposes:changed&&mode==="scope-lost"?["gmail-send"]:["gmail-inbox"]};
     return null;
   }}}},"google-workspace workspace-gmail-inbox workspace-gmail-send");
   p.get("account-setup").hidden=true;
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const btn=(root,label)=>walk(root).find(n=>n._text===label&&n.listeners.click);
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   await say("Preview Gmail label: School");
   const panel=p.get("chat-pending-reviews"),list=p.get("chat-pending-review-list");
   panel.open=true;p.run("renderPendingChatReviewPanel()");
   const preview=btn(chat,"Review Gmail label selection"),jump=btn(list,"Go to Workspace Gmail preview");
   if(mode==="setup")await p.get("open-account-setup").listeners.click();
   if(mode==="expired")p.timers.at(-1)();
   if(mode==="changed"||mode==="scope-lost"){changed=true;await say("Check Gmail inbox status");}
   const before=calls.slice();
   jump?.listeners.click();
   rows.push({mode,jump:!!jump,focus:preview.focused===true,before,calls,
     listed:!!btn(list,"Go to Workspace Gmail preview")});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(mode=row["mode"]):
                self.assertTrue(row["jump"])
                self.assertEqual(row["focus"], row["mode"] == "current")
                self.assertEqual(row["listed"], row["mode"] == "current")
                self.assertEqual(row["before"], row["calls"])
                self.assertTrue(all(q == {"workspace_action": "status"} for q in row["calls"]))

    def test_named_gmail_label_survives_setup_without_automatic_preview(self):
        result = self.run_script(r"""
 const rows=[];
 const label="School / ACCT";
 for (const mode of ["current","cleared","setup-reopened"]) {
   const calls=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
     calls.push(request);
     const status={profile:"inbox-connection-status-v1",message:"Synthetic inbox status"};
     if(request.inbox_action==="connect") return {...status,phase:"awaiting-consent"};
     if(request.inbox_action==="status") return {...status,phase:"connected"};
     return {...status,phase:"disconnected"};
   }}}},"gmail gmail-inbox");
   p.get("chat-text").value="Preview Gmail label: "+label;
   await p.run("sendChat({preventDefault(){}})");
   const transcript=p.get("chat-transcript"), walk=n=>[n,...n.children.flatMap(walk)];
   const button=label=>walk(transcript).find(n=>n.textContent===label && n.listeners.click);
   await button("Connect Gmail inbox").listeners.click();
   await p.run("window.onFocus()");
   const preview=button("Review Gmail label “"+label+"”");
   const before=calls.slice();
   if(mode==="cleared") await p.run("clearChat()");
   if(mode==="setup-reopened"){
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
   }
   await preview.listeners.click();
   rows.push({before,calls});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        active, cleared, reopened = result
        preview = {'inbox_action': 'read-label', 'requested_label': 'School / ACCT'}
        before = [preview, {'inbox_action': 'connect'}, {'inbox_action': 'status'}]
        self.assertEqual(active['before'], before)
        self.assertEqual(cleared['before'], before)
        self.assertEqual(active['calls'], before + [preview])
        self.assertEqual(cleared['calls'], before + [{'cancel': True}])
        self.assertEqual(reopened['calls'], before)


    def test_messages_calendar_can_resume_after_standalone_connection(self):
        rows = self.run_script(r"""
 const rows=[];
 for (const day of [null, "2030-12-03"]) {
 for (const state of ["current", "replaced", "revoked", "cleared"]) {
   const calls=[], token="a".repeat(32);
   let connected=false;
   const lookup=deferred();
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
     calls.push(request);
     const status={profile:"calendar-connection-status-v1",message:"Synthetic Calendar status"};
     if(request.messages_route==="calendar-review"){
       if(connected && state==="cleared") return lookup.promise;
       if(connected && state==="revoked") return {status:"unavailable"};
       return {status:"review-available",day,token:connected && state==="replaced" ? "b".repeat(32) : token};
     }
     if(request.calendar_action==="connect") return {...status,phase:"awaiting-consent"};
     if(request.calendar_action==="status") return {...status,phase:"connected"};
     return connected ? {profile:"calendar-primary-window-v1",calendar_zone:"UTC",candidates:[],usable_complete:true,
       ...(day ? {requested_day:day,day_zone:"UTC"} : {})} :
       {...status,phase:"disconnected"};
   }}}},"google-calendar messages-calendar");
   const transcript=p.get("chat-transcript"), walk=n=>[n,...n.children.flatMap(walk)];
   const button=label=>walk(transcript).find(n=>n.textContent===label && n.listeners.click);
   await p.get("chat-messages-calendar").listeners.click();
   await button("Review Calendar read").listeners.click();
   await button("Connect Google Calendar").listeners.click();
   connected=true;
   await p.run("window.onFocus()");
   const read=button("Review Calendar for "+(day || "the next 24 hours"));
   const before=calls.slice();
   if(read) {
     const pending=read.listeners.click();
     if(state==="cleared") {
       await p.run("clearChat()");
       lookup.resolve({status:"review-available",day,token});
     }
     await pending;
   }
   rows.push({state,day,offered:Boolean(read),before,calls,text:transcript.textContent});
 }

 }
 process.stdout.write(JSON.stringify(rows));
""")
        review = {'messages_route': 'calendar-review'}
        self.assertEqual(len(rows), 8)
        for row in rows:
            day, state = row['day'], row['state']
            read = {'calendar_action': 'read-day' if day else 'read', 'messages_calendar_token': 'a' * 32}
            if day:
                read['day'] = day
            with self.subTest(day=day, state=state):
                self.assertTrue(row['offered'])
                self.assertEqual(row['before'], [
                    review, review, read, {'calendar_action': 'connect'}, {'calendar_action': 'status'},
                ])
                after = {'current': [read], 'cleared': [{'cancel': True}]}.get(state, [])
                self.assertEqual(row['calls'], row['before'] + [review] + after)
                self.assertEqual('No eligible events were returned.' in row['text'], state == 'current')

    def test_account_setup_retires_calendar_reply_review_from_previous_view(self):
        calls = self.run_script(r"""
 const calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request);
   if(request.messages_route==="calendar-review")
     return {status:"review-available",day:null,token:"a".repeat(32)};
   return {profile:"calendar-primary-window-v1",calendar_zone:"UTC",usable_complete:true,
     candidates:[],messages_reply_available:true};
 }}}},"google-calendar messages-calendar");
 await p.get("skip-account-setup").listeners.click();
 await p.get("chat-messages-calendar").listeners.click();
 const walk=n=>[n,...n.children.flatMap(walk)];
 const button=label=>walk(p.get("chat-transcript")).find(n=>n.textContent===label && n.listeners.click);
 await button("Review Calendar read").listeners.click();
 await p.get("open-account-setup").listeners.click();
 await p.get("skip-account-setup").listeners.click();
 await button("Review reply in Apple Messages").listeners.click();
 process.stdout.write(JSON.stringify(calls));
""")
        self.assertFalse(any(call.get('messages_route') == 'calendar-reply' for call in calls))

    def test_calendar_send_finishing_after_setup_change_preserves_exact_outcome_check(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const mode of ["accepted","canceled","bridge-error","current-canceled"]) {
 const calls=[];
 let resolve, reject;
 const pending=new Promise((yes,no)=>{resolve=yes;reject=no;});
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request);
   if(request.messages_route==="calendar-review")
     return {status:"review-available",day:null,token:"a".repeat(32)};
   if(request.messages_route==="calendar-reply") return pending;
   if(request.messages_route==="calendar-outcome") return {submission:"accepted",delivery:"delivered"};
   return {profile:"calendar-primary-window-v1",calendar_zone:"UTC",usable_complete:true,
     candidates:[],messages_reply_available:true};
 }}}},"google-calendar messages-calendar");
 await p.get("skip-account-setup").listeners.click();
 await p.get("chat-messages-calendar").listeners.click();
 const transcript=p.get("chat-transcript"), walk=n=>[n,...n.children.flatMap(walk)];
 const button=label=>walk(transcript).reverse().find(n=>n.textContent===label && n.listeners.click && !n.hidden);
 await button("Review Calendar read").listeners.click();
 const send=button("Review reply in Apple Messages");
 const finished=send.listeners.click();
 if(mode!=="current-canceled") {
   await p.get("open-account-setup").listeners.click();
   await p.get("skip-account-setup").listeners.click();
 }
 if(mode==="bridge-error")reject(Error("synthetic bridge interruption"));
 else resolve({status:mode==="accepted"?"accepted":"canceled"});
 await finished;
 const before=transcript.textContent, canRetry=!send.disabled;
 const lookup=button("Check this Calendar reply");
 if(!canRetry)await lookup.listeners.click();
 rows.push({mode,calls,before,canRetry,after:transcript.textContent});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        replay = {'messages_route': 'calendar-reply', 'messages_calendar_token': 'a' * 32}
        current = rows.pop()
        self.assertTrue(current['canRetry'])
        self.assertIn('Calendar reply canceled.', current['after'])
        self.assertEqual(current['calls'][-1], replay)
        for row in rows:
            with self.subTest(mode=row['mode']):
                self.assertFalse(row['canRetry'])
                self.assertNotIn('The Messages transport accepted the Calendar reply.', row['before'])
                self.assertIn('Check this Calendar reply for its recorded outcome.', row['before'])
                self.assertIn('Delivery was confirmed.', row['after'])
                self.assertEqual(row['calls'][-2:], [
                    {'messages_route': 'calendar-reply', 'messages_calendar_token': 'a' * 32},
                    {'messages_route': 'calendar-outcome', 'messages_calendar_token': 'a' * 32},
                ])
                self.assertEqual(sum('calendar_action' in request for request in row['calls']), 1)

    def test_account_setup_retires_calendar_planning_controls(self):
        row = self.run_script(r"""
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   if(request.messages_route==="calendar-review")
     return {status:"review-available",day:null,token:"a".repeat(32)};
   return {profile:"calendar-primary-window-v1",calendar_zone:"UTC",usable_complete:true,
     candidates:[]};
 }}}},"google-calendar messages-calendar");
 await p.get("skip-account-setup").listeners.click();
 await p.get("chat-messages-calendar").listeners.click();
 const walk=n=>[n,...n.children.flatMap(walk)];
 const transcript=p.get("chat-transcript");
 const button=label=>walk(transcript).find(n=>n.textContent===label && n.listeners.click);
 await button("Review Calendar read").listeners.click();
 await p.get("open-account-setup").listeners.click();
 await p.get("skip-account-setup").listeners.click();
 await button("Suggest a 30-minute window").listeners.click();
 await button("Compare with my reviewed plan").listeners.click();
 await button("Show beside my daily briefing").listeners.click();
 process.stdout.write(JSON.stringify(transcript.textContent));
""")
        self.assertIn("Read Google Calendar again for a current suggestion.", row)
        self.assertIn("Read Google Calendar again for a current comparison.", row)
        self.assertIn("Read Google Calendar again before using its window in a briefing.", row)
        self.assertNotIn("Calendar planning suggestion", row)

    def test_account_setup_discards_pending_calendar_read_results(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const fromMessages of [true,false]) {
 const provider=deferred(), entered=deferred();
 const exact={status:"review-available",day:null,token:"a".repeat(32)};
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   if(request.messages_route==="calendar-review") return exact;
   entered.resolve();
   return provider.promise;
 }}}},"google-calendar messages-calendar");
 await p.get("skip-account-setup").listeners.click();
 if(fromMessages) await p.get("chat-messages-calendar").listeners.click();
 const walk=n=>[n,...n.children.flatMap(walk)];
 const transcript=p.get("chat-transcript");
 const read=walk(transcript).find(n=>n.textContent==="Review Calendar read" && n.listeners.click);
 const pending=fromMessages ? read.listeners.click() : p.run('googleCalendarFromChat("read")');
 await entered.promise;
 await p.get("open-account-setup").listeners.click();
 await p.get("skip-account-setup").listeners.click();
 provider.resolve({profile:"calendar-primary-window-v1",calendar_zone:"UTC",usable_complete:true,
   candidates:[{title:"Old account event",timing:{kind:"all-day",start:"2030-12-03",
     end_exclusive:"2030-12-04",zone:"UTC"},status:"confirmed",blocks_time:true}]});
 await pending;
 rows.push(transcript.textContent);
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            self.assertNotIn('Old account event', row)

    def test_account_setup_supersedes_pending_messages_calendar_read_lookup(self):
        reads = self.run_script(r"""
 const lookup=deferred(), reads=[];
 const exact={status:"review-available",day:null,token:"a".repeat(32)};
 let checks=0;
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   if(request.messages_route==="calendar-review") return checks++ ? lookup.promise : exact;
   reads.push(request);
   return {profile:"calendar-primary-window-v1",calendar_zone:"UTC",candidates:[],usable_complete:true};
 }}}},"google-calendar messages-calendar");
 await p.get("skip-account-setup").listeners.click();
 await p.get("chat-messages-calendar").listeners.click();
 const walk=n=>[n,...n.children.flatMap(walk)];
 const read=walk(p.get("chat-transcript")).find(n=>n.textContent==="Review Calendar read" && n.listeners.click);
 const pending=read.listeners.click();
 await p.get("open-account-setup").listeners.click();
 await p.get("skip-account-setup").listeners.click();
 lookup.resolve(exact);
 await pending;
 process.stdout.write(JSON.stringify(reads));
""")
        self.assertEqual(reads, [])

    def test_account_setup_supersedes_pending_messages_calendar_card_open(self):
        count = self.run_script(r"""
 const lookup=deferred();
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   if(request.messages_route==="calendar-review") return lookup.promise;
 }}}},"google-calendar messages-calendar");
 await p.get("skip-account-setup").listeners.click();
 const pending=p.get("chat-messages-calendar").listeners.click();
 await p.get("open-account-setup").listeners.click();
 await p.get("skip-account-setup").listeners.click();
 lookup.resolve({status:"review-available",day:null,token:"a".repeat(32)});
 await pending;
 const walk=n=>[n,...n.children.flatMap(walk)];
 process.stdout.write(JSON.stringify(walk(p.get("chat-transcript")).filter(n=>n.textContent==="Review Calendar read" && n.listeners.click).length));
""")
        self.assertEqual(count, 0)

    def test_new_calendar_read_supersedes_pending_messages_card_open(self):
        count = self.run_script(r"""
 const lookup=deferred();
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   if(request.messages_route==="calendar-review") return lookup.promise;
   return {profile:"calendar-primary-window-v1",calendar_zone:"UTC",candidates:[],usable_complete:true};
 }}}},"google-calendar messages-calendar");
 const pending=p.get("chat-messages-calendar").listeners.click();
 await p.run('googleCalendarFromChat("read")');
 lookup.resolve({status:"review-available",day:null,token:"a".repeat(32)});
 await pending;
 const walk=n=>[n,...n.children.flatMap(walk)];
 process.stdout.write(JSON.stringify(walk(p.get("chat-transcript")).filter(n=>n.textContent==="Review Calendar read" && n.listeners.click).length));
""")
        self.assertEqual(count, 0)

    def test_latest_messages_calendar_lookup_can_retry_after_bridge_failure(self):
        row = self.run_script(r"""
 const reads=[], older=deferred(), newer=deferred();
 const exact={status:"review-available",day:null,token:"a".repeat(32)};
 let checks=0;
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   if(request.messages_route==="calendar-review") {
     const index=checks++;
     return index===2 ? older.promise : index===3 ? newer.promise : exact;
   }
   reads.push(request);
   return {profile:"calendar-primary-window-v1",calendar_zone:"UTC",candidates:[],usable_complete:true};
 }}}},"google-calendar messages-calendar");
 const open=p.get("chat-messages-calendar");
 await open.listeners.click();
 await open.listeners.click();
 const walk=n=>[n,...n.children.flatMap(walk)];
 const cards=walk(p.get("chat-transcript")).filter(n=>n.textContent==="Review Calendar read" && n.listeners.click);
 const pending=cards.map(card=>card.listeners.click());
 newer.resolve(Promise.reject(new Error("temporary bridge failure")));
 await pending[1];
 older.resolve(exact);
 await pending[0];
 const before=reads.slice(), retryEnabled=!cards[1].disabled;
 await cards[1].listeners.click();
 process.stdout.write(JSON.stringify({before,retryEnabled,reads,checks}));
""")
        self.assertEqual(row, {
            'before': [], 'retryEnabled': True, 'checks': 5,
            'reads': [{'calendar_action': 'read', 'messages_calendar_token': 'a' * 32}],
        })

    def test_latest_messages_calendar_card_owns_pending_read(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const first of [0,1]) {
   const calls=[], lookups=[deferred(),deferred()], token="a".repeat(32);
   const exact={status:"review-available",day:null,token};
   let checks=0;
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
     if(request.messages_route==="calendar-review"){
       const index=checks++;
       return index<2 ? exact : lookups[index-2].promise;
     }
     calls.push(request);
     return {profile:"calendar-primary-window-v1",calendar_zone:"UTC",candidates:[],usable_complete:true};
   }}}},"google-calendar messages-calendar");
   const open=p.get("chat-messages-calendar");
   await open.listeners.click();
   await open.listeners.click();
   const walk=n=>[n,...n.children.flatMap(walk)];
   const cards=walk(p.get("chat-transcript")).filter(n=>n.textContent==="Review Calendar read" && n.listeners.click);
   const pending=cards.map(card=>card.listeners.click());
   lookups[first].resolve(exact);
   await pending[first];
   const early=calls.length;
   lookups[1-first].resolve(exact);
   await pending[1-first];
   rows.push({early,calls});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        read = {'calendar_action': 'read', 'messages_calendar_token': 'a' * 32}
        self.assertEqual(rows, [{'early': 0, 'calls': [read]}, {'early': 1, 'calls': [read]}])

    def test_new_calendar_read_supersedes_pending_messages_review_lookup(self):
        calls = self.run_script(r"""
 const calls=[], lookup=deferred(), token="a".repeat(32);
 let lookups=0;
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
   calls.push(request);
   if(request.messages_route==="calendar-review"){
     if(++lookups>1) return lookup.promise;
     return {status:"review-available",day:null,token};
   }
   return {profile:"calendar-primary-window-v1",calendar_zone:"UTC",candidates:[],usable_complete:true};
 }}}},"google-calendar messages-calendar");
 await p.get("chat-messages-calendar").listeners.click();
 const walk=n=>[n,...n.children.flatMap(walk)];
 const read=walk(p.get("chat-transcript")).find(n=>n.textContent==="Review Calendar read" && n.listeners.click);
 const pending=read.listeners.click();
 await p.run('googleCalendarFromChat("read")');
 lookup.resolve({status:"review-available",day:null,token});
 await pending;
 process.stdout.write(JSON.stringify(calls));
""")
        self.assertEqual(calls, [
            {'messages_route': 'calendar-review'},
            {'messages_route': 'calendar-review'},
            {'calendar_action': 'read'},
        ])

    def test_messages_calendar_can_return_from_workspace_setup_without_automatic_read(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const state of ["current","replaced","cleared","unavailable","retry","setup-reopened"]) {
   const calls=[], lookup=deferred();
   let connected=false, token="a".repeat(32), checkedAfterSetup=0;
   const day="2030-12-03";
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
     calls.push(request);
     if(request.messages_route==="calendar-review") {
       if(connected && state==="setup-reopened") return lookup.promise;
       if(connected && state==="unavailable") return {status:"unavailable"};
       if(connected && state==="retry" && ++checkedAfterSetup===1)
         return {status:"review-available",day,token:null};
       return {status:"review-available",day,token};
     }
     if(request.workspace_action==="status") return connected ?
       {phase:"connected",email:"calendar@example.test",generation:2,granted_purposes:["calendar-read"]} :
       {phase:"disconnected"};
     return connected ? {profile:"calendar-primary-window-v1",requested_day:day,
       day_zone:"UTC",calendar_zone:"UTC",candidates:[],usable_complete:true} :
       {profile:"calendar-connection-status-v1",phase:"disconnected",message:"Calendar disconnected"};
   }}}},"google-workspace workspace-calendar-read messages-calendar");
   const transcript=p.get("chat-transcript"), walk=n=>[n,...n.children.flatMap(walk)];
   const click=async label=>await walk(transcript).find(n=>n.textContent===label && n.listeners.click).listeners.click();
   await p.get("chat-messages-calendar").listeners.click();
   await click("Review Calendar read");
   await click("Open Google Workspace setup");
   connected=true;
   if(state==="replaced") token="b".repeat(32);
   await p.get("skip-account-setup").listeners.click();
   if(state==="cleared") await p.run("clearChat()");
   const before=calls.slice();
   const retry=walk(transcript).find(n=>n.textContent==="Review Calendar request again" && n.listeners.click);
   if(retry) {
     const pending=retry.listeners.click();
     if(state==="setup-reopened") {
       await p.get("open-account-setup").listeners.click();
       await p.get("skip-account-setup").listeners.click();
       lookup.resolve({status:"review-available",day,token});
     }
     await pending;
   }
   if(state==="retry") await retry.listeners.click();
   rows.push({before,calls,text:transcript.textContent,offered:!!retry});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertTrue(all(row['offered'] for row in rows[:2]))
        self.assertFalse(rows[2]['offered'])
        self.assertEqual(rows[2]['calls'], rows[2]['before'])
        for row in rows[:2]:
            self.assertEqual(row['before'], [
                {'messages_route': 'calendar-review'}, {'messages_route': 'calendar-review'},
                {'calendar_action': 'read-day', 'day': '2030-12-03', 'messages_calendar_token': 'a' * 32},
                {'workspace_action': 'status'},
            ])
        self.assertEqual(rows[0]['calls'], rows[0]['before'] + [
            {'messages_route': 'calendar-review'},
            {'calendar_action': 'read-day', 'day': '2030-12-03', 'messages_calendar_token': 'a' * 32},
        ])
        self.assertEqual(rows[1]['calls'], rows[1]['before'] + [{'messages_route': 'calendar-review'}])
        self.assertIn('request changed', rows[1]['text'])
        self.assertEqual(rows[3]['calls'], rows[3]['before'] + [{'messages_route': 'calendar-review'}])
        self.assertEqual(rows[4]['calls'], rows[4]['before'] + [
            {'messages_route': 'calendar-review'}, {'messages_route': 'calendar-review'},
            {'calendar_action': 'read-day', 'day': '2030-12-03', 'messages_calendar_token': 'a' * 32},
        ])
        self.assertEqual(rows[5]['calls'], rows[5]['before'] + [
            {'messages_route': 'calendar-review'}, {'workspace_action': 'status'},
        ])

    def test_messages_calendar_handoff_refuses_malformed_request_before_read(self):
        result = self.run_script(r"""
 const rows=[];
 for (const packet of [{day:20301203,token:"a".repeat(32)},
                      {day:"2030-02-30",token:"a".repeat(32)},
                      {day:null,token:["a".repeat(32)]}]) {
   const calls=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
     calls.push(request);
     return {status:"review-available",...packet};
   }}}},"google-calendar messages-calendar");
   await p.get("chat-messages-calendar").listeners.click();
   rows.push({calls,text:p.get("chat-transcript").textContent});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in result:
            self.assertEqual(row['calls'], [{'messages_route': 'calendar-review'}])
            self.assertIn('No current Messages Calendar request is available', row['text'])
            self.assertNotIn('Review Calendar read', row['text'])

    def test_messages_calendar_outcome_can_be_checked_without_another_provider_read(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const outcome of ["delivered","unavailable","malformed","stale","setup-changed","historical"]){
   const calls=[], pending=deferred();
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
     calls.push(request);
     if(request.messages_route==="calendar-review") return {status:"review-available",day:null,token:"a".repeat(32)};
     if(request.messages_route==="calendar-outcome") return pending.promise;
   }}}},"google-calendar messages-calendar");
   await p.get("chat-messages-calendar").listeners.click();
   const transcript=p.get("chat-transcript"), walk=n=>[n,...n.children.flatMap(walk)];
   const check=walk(transcript).find(n=>n.textContent==="Check this Calendar reply" && n.listeners.click);
   const changeSetup=async()=>{
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
   };
   if(outcome==="historical") await changeSetup();
   const result=check.listeners.click();
   if(outcome==="setup-changed") await changeSetup();
   if(outcome==="stale") await p.run("clearChat()");
   pending.resolve({unavailable:{status:"unavailable"}, malformed:{delivery:"delivered"}}[outcome] ||
     {submission:"accepted",delivery:"delivered"});
   await result;
   const initialText=transcript.textContent;
   if(outcome==="setup-changed") await check.listeners.click();
   rows.push({calls,initialText,text:transcript.textContent});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            self.assertEqual(row['calls'][:2], [
                {'messages_route': 'calendar-review'},
                {'messages_route': 'calendar-outcome', 'messages_calendar_token': 'a' * 32},
            ])
            self.assertFalse(any('calendar_action' in request for request in row['calls']))
        self.assertIn('Delivery was confirmed', rows[0]['text'])
        self.assertIn('outcome is unavailable', rows[1]['text'])
        self.assertIn('outcome is unavailable', rows[2]['text'])
        self.assertNotIn('Delivery was confirmed', rows[2]['text'])
        self.assertNotIn('Delivery was confirmed', rows[3]['text'])
        self.assertNotIn('Delivery was confirmed', rows[4]['initialText'])
        self.assertEqual(rows[4]['calls'][1:], [
            {'messages_route': 'calendar-outcome', 'messages_calendar_token': 'a' * 32},
            {'messages_route': 'calendar-outcome', 'messages_calendar_token': 'a' * 32},
        ])
        self.assertIn('Delivery was confirmed', rows[4]['text'])
        self.assertIn('Delivery was confirmed', rows[5]['text'])

    def test_messages_calendar_read_retries_only_an_unconfirmed_local_request(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const mode of ["unconfirmed","malformed","error","changed","revoked","cleared"]) {
   const calls=[], check=deferred();
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
     calls.push(request);
     if(request.messages_route==="calendar-review") {
       if(calls.length===2) {
         if(mode==="cleared")return check.promise;
         if(mode==="unconfirmed")return null;
         if(mode==="malformed")return {status:"review-available",day:null,token:null};
         if(mode==="error")throw Error("synthetic local bridge error");
         if(mode==="revoked")return {status:"unavailable"};
         return {status:"review-available",day:null,token:"b".repeat(32)};
       }
       return {status:"review-available",day:null,token:"a".repeat(32)};
     }
     return {profile:"calendar-connection-status-v1",phase:"disconnected",message:"Calendar disconnected"};
   }}}},"google-calendar messages-calendar");
   await p.get("chat-messages-calendar").listeners.click();
   const chat=p.get("chat-transcript"), walk=n=>[n,...n.children.flatMap(walk)];
   const button=walk(chat).find(n=>n.textContent==="Review Calendar read" && n.listeners.click);
   const pending=button.listeners.click();
   if(mode==="cleared") {
     await p.get("chat-clear").listeners.click();
     check.resolve({status:"review-available",day:null,token:"a".repeat(32)});
   }
   await pending;
   const disabled=button.disabled;
   await button.listeners.click();
   rows.push({mode,disabled,calls,text:chat.textContent});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        for row in rows:
            with self.subTest(mode=row['mode']):
                retry = row['mode'] in {'unconfirmed', 'malformed', 'error'}
                self.assertEqual(row['disabled'], not retry)
                if row['mode'] == 'cleared':
                    self.assertEqual(row['calls'][-1], {'cancel': True})
                lookups = [call for call in row['calls'] if 'cancel' not in call]
                self.assertEqual(len(lookups), 4 if retry else 2)
                if retry:
                    self.assertEqual(row['calls'][-1], {'calendar_action': 'read', 'messages_calendar_token': 'a' * 32})
                elif row['mode'] != 'cleared':
                    self.assertIn('request changed', row['text'])

    def test_messages_calendar_handoff_needs_explicit_read_and_current_request(self):
        result = self.run_script(r"""
 const rows=[];
 for(const [revoked, configuration, stale] of [[false,"google-calendar",false],[true,"google-calendar",false],[false,"google-workspace workspace-calendar-read",false],[false,"google-calendar",true]]) {
   const calls=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
     calls.push(request);
     if(request.messages_route==="calendar-review") return revoked && calls.length===2 ?
       {status:"unavailable"} : {status:"review-available",day:null,token:"a".repeat(32)};
     return {profile:"calendar-connection-status-v1",phase:"disconnected",message:"Calendar disconnected"};
   }}}},configuration+" messages-calendar");
   const action=p.get("chat-messages-calendar");
   await action.listeners.click();
   const transcript=p.get("chat-transcript"), walk=n=>[n,...n.children.flatMap(walk)];
   const read=walk(transcript).find(n=>n.textContent==="Review Calendar read" && n.listeners.click);
   const before=calls.slice();
   if(stale){
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
   }
   await read.listeners.click();
   rows.push({before,calls,text:transcript.textContent,hidden:action.hidden});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        active, revoked, workspace, stale = result
        lookup = {'messages_route': 'calendar-review'}
        self.assertFalse(active['hidden'])
        self.assertEqual(active['before'], [lookup])
        self.assertEqual(active['calls'], [lookup, lookup,
                                          {'calendar_action': 'read', 'messages_calendar_token': 'a' * 32}])
        self.assertEqual(workspace['calls'], active['calls'])
        self.assertIn('Open Google Workspace setup', workspace['text'])
        self.assertEqual(revoked['calls'], [lookup, lookup])
        self.assertIn('request changed', revoked['text'])
        self.assertEqual(stale['calls'], [lookup])


    def test_gmail_calendar_and_saved_canvas_readers_recover_unsent_professor_wording_locally(self):
        rows = self.run_script(r"""

 const rows=[];
 const partial=["Preview Gmail label: Course work","Show my Google Calendar"];
 const phrases=[
"Check Gmail inbox status","Preview Gmail label: Course work","Find in my Gmail label “Course work”: exam",
     "Choose a Gmail label","Preview my Gmail inbox","Show my Google Calendar",
     "Show my Google Calendar tomorrow","Show my daily briefing with Google Calendar tomorrow",
     "Compare my Google Calendar with my reviewed plan","Show my daily briefing with Google Calendar",
     "Show saved Canvas assignments","Check Calendar availability refresh",
     "Review recurring Calendar availability","Pause Calendar availability refresh",
     "Suggest 30 minutes from Workspace Calendar availability"];
 for(const [index,phrase] of [...phrases,...partial].entries()){
   const origin="https://school.example.test",calls=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(q.course_clue)return {profile:"canvas-discover-courses-v1",course_clue:"ACCT",origin,
       matches:[{course_id:"82",code:"ACCT",name:"Accounting"}],coverage_complete:false};
     if(q.syllabus_course_id)return {profile:"canvas-discover-syllabus-v1",origin,
       course_id:"82",contacts:[],resource_sha256:"e".repeat(64),draft_ticket:"c".repeat(32),
       teachers:[{name:"Instructor",address:"teacher@example.test",section_id:"3"}],student_sections:["3"]};
     if(q.calendar_action?.startsWith("availability-"))return {profile:"calendar-availability-v1",phase:"paused"};
     if(q.workspace_action==="status")return {phase:"connected",email:"reader@example.test",generation:9,
       requested_purposes:["gmail-inbox","gmail-send","calendar-read"],granted_purposes:["gmail-inbox","gmail-send","calendar-read"]};
     return null;
   }}}},"canvas google-workspace workspace-gmail-inbox workspace-gmail-send workspace-calendar-read");
   await p.get("skip-account-setup").listeners.click();
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const button=label=>walk(chat).find(n=>n._text===label&&n.listeners.click);
   await say("Email my ACCT professor");
   await button("ACCT · Accounting").listeners.click();
   await button("Draft to Instructor <teacher@example.test> · Section 3").listeners.click();
   const hadDraft=p.run("Boolean(pendingProfessorWording)");
   const subject=index===phrases.length ? "" : "Edited subject";
   const body=index===phrases.length+1 ? "" : "Edited body for class.";
   if(subject) await say("Professor draft subject: "+subject);
   if(body) await say("Professor draft body: "+body);
   await say(phrase);
   const live=p.run("Boolean(pendingProfessorWording)"), recovery=button("Reuse wording in a new local draft");
   const beforeRecovery=calls.length;
   await recovery?.listeners.click();
   const fresh=p.run("pendingProfessorCourse?.draftOnly===true && pendingProfessorCourse?.topic==="+
     JSON.stringify(subject)+" && pendingProfessorCourse?.wording==="+JSON.stringify(body));
   rows.push({phrase,hadDraft,liveDraft:live,reusable:Boolean(recovery),fresh,callsBeforeRecovery:beforeRecovery,callsAfterRecovery:calls.length,
     sent:calls.some(q=>q.message_body)});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 17)
        for row in rows:
            with self.subTest(phrase=row["phrase"]):
                self.assertTrue(row["hadDraft"])
                status = row["phrase"] in ("Check Gmail inbox status", "Check Calendar availability refresh",
                                           "Suggest 30 minutes from Workspace Calendar availability")
                self.assertEqual(row["liveDraft"], status)
                self.assertEqual(row["reusable"], not status)
                self.assertEqual(row["fresh"], not status)
                self.assertEqual(row["callsBeforeRecovery"], row["callsAfterRecovery"])
                self.assertFalse(row["sent"])


    def test_recovering_professor_wording_survives_another_reader_before_course_choice(self):
        rows = self.run_script(r"""

 const rows=[];
 const scenarios=[
   ["Gmail", "Preview Gmail label: Course work", true],
   ["Calendar", "Show my Google Calendar", true],
   ["Canvas", "Show saved Canvas assignments", true],
   ["setup", "Show my Google Calendar", false],
   ["cancel", "Show my Google Calendar", false],
 ];
 for(const [scenario,phrase,expected] of scenarios){
   const origin="https://school.example.test",calls=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(q.course_clue)return {profile:"canvas-discover-courses-v1",course_clue:"ACCT",origin,
       matches:[{course_id:"82",code:"ACCT",name:"Accounting"}],coverage_complete:false};
     if(q.syllabus_course_id)return {profile:"canvas-discover-syllabus-v1",origin,
       course_id:"82",contacts:[],resource_sha256:"e".repeat(64),draft_ticket:"c".repeat(32),
       teachers:[{name:"Instructor",address:"teacher@example.test",section_id:"3"}],student_sections:["3"]};
     if(q.workspace_action==="status")return {phase:"connected",email:"reader@example.test",generation:9,
       requested_purposes:["gmail-inbox","gmail-send","calendar-read"],granted_purposes:["gmail-inbox","gmail-send","calendar-read"]};
     return null;
   }}}},"canvas google-workspace workspace-gmail-inbox workspace-gmail-send workspace-calendar-read");
   await p.get("skip-account-setup").listeners.click();
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const button=label=>walk(chat).find(n=>n._text===label&&n.listeners.click);
   await say("Email my ACCT professor");
   await button("ACCT · Accounting").listeners.click();
   await button("Draft to Instructor <teacher@example.test> · Section 3").listeners.click();
   const hadDraft=p.run("Boolean(pendingProfessorWording)");
   const subject="Edited subject", body="Edited body for class.";
   await say("Professor draft subject: "+subject);
   await say("Professor draft body: "+body);
   await say("Preview my Gmail inbox");
   const live=p.run("Boolean(pendingProfessorWording)"), recovery=button("Reuse wording in a new local draft");
   await recovery?.listeners.click();
   if(scenario==="setup"){
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
   }
   if(scenario==="cancel"){
     await say("Cancel my professor email");
     if(!chat.textContent.includes("Email request canceled. Nothing was read or sent."))throw Error("typed cancellation did not complete");
   }
   await say(phrase);
   const fresh=p.run("pendingProfessorCourse?.draftOnly===true && pendingProfessorCourse?.topic==="+
     JSON.stringify(subject)+" && pendingProfessorCourse?.wording==="+JSON.stringify(body));
   const beforeLookup=calls.length;
   await say("Course: ACCT");
   const lookedUp=calls.slice(beforeLookup).filter(q=>q.course_clue==="ACCT").length;
   rows.push({scenario,expected,hadDraft,liveDraft:live,reusable:Boolean(recovery),fresh,lookedUp,
     sent:calls.some(q=>q.message_body)});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 5)
        for row in rows:
            with self.subTest(scenario=row["scenario"]):
                self.assertTrue(row["hadDraft"])
                self.assertFalse(row["liveDraft"])
                self.assertTrue(row["reusable"])
                self.assertEqual(row["fresh"], row["expected"])
                self.assertEqual(row["lookedUp"], int(row["expected"]))
                self.assertFalse(row["sent"])

    def test_uncertain_professor_receipt_remains_read_only_after_another_reader_request(self):
        rows = self.run_script(r"""

 const rows=[];
 for(const mode of ["continue","canvas","setup","cancel","disconnect"]){
 const origin="https://school.example.test",calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
   calls.push(q);
   if(q.course_clue)return {profile:"canvas-discover-courses-v1",course_clue:"ACCT",origin,
     matches:[{course_id:"82",code:"ACCT",name:"Accounting"}],coverage_complete:false};
   if(q.syllabus_course_id)return {profile:"canvas-discover-syllabus-v1",origin,course_id:"82",contacts:[],
     resource_sha256:"e".repeat(64),draft_ticket:"c".repeat(32),teachers:[
        {name:"Instructor",address:"teacher@example.test",section_id:"3"},
        {name:"Alternate",address:"alternate@example.test",section_id:"4"}],student_sections:["3"]};
   if(q.canvas_action==="saved-assignments")return {
     profile:"canvas-saved-assignments-v1",origin,items:[],next_ticket:null};
   if(q.message_body)return q.draft_outcome_only
     ? {profile:"canvas-gmail-send-result-v1",status:"gmail-already-accepted",receipt:"synthetic-receipt"}
     : {profile:"canvas-gmail-send-result-v1",status:"outcome-unknown"};
   if(q.workspace_action==="status")return {phase:"connected",email:"reader@example.test",generation:9,
     requested_purposes:["gmail-inbox","gmail-send"],granted_purposes:["gmail-inbox","gmail-send"]};
 }}}},"canvas google-workspace workspace-gmail-inbox workspace-gmail-send");
 await p.get("skip-account-setup").listeners.click();
 const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
 const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
 const button=name=>walk(chat).findLast(n=>n._text===name&&n.listeners.click);
 const course="ACCT · Accounting",teacher="Instructor <teacher@example.test> · Section 3";
 await say("Email my ACCT professor with subject “Office hours” and message “Can we meet?”");
 await button(course).listeners.click();await button("Draft to "+teacher).listeners.click();
 await say("Review my professor draft");
 await say("Recheck saved Gmail outcome");await say("Course: ACCT");
 await button(course).listeners.click();await button("Check outcome for "+teacher).listeners.click();
 await say("Preview Gmail label: Course work");
 const outcome=p.run("pendingProfessorRecovery?.outcomeOnly===true");
 const prior=calls.length;
 await button("Recheck saved Gmail outcome").listeners.click();
 const receiptPrompt=()=>p.run('pendingProfessorCourse?.draftOnly?.type==="outcome" && pendingProfessorCourse?.draftOnly?.recipient==="teacher@example.test"');
 const beforeSwitch=receiptPrompt();
 const noDispatch=calls.length===prior;
 if(mode==="setup"){
   await p.get("open-account-setup").listeners.click();
   await p.get("skip-account-setup").listeners.click();
 }else if(mode==="cancel"){
   await say("Cancel my professor email");
   if(!chat.textContent.includes("Check Sent for the email outcome"))throw Error("lost uncertain outcome warning");
 }
 await say(mode==="disconnect"?"Disconnect Google Calendar":
   mode==="canvas"?"Show saved Canvas assignments":"Show my Google Calendar");
 const afterSwitch=receiptPrompt();
 await say("Course: ACCT");
 if(afterSwitch){
   await button(course).listeners.click();
   if(button("Check outcome for Alternate <alternate@example.test> · Section 4"))
     throw Error("receipt recheck allowed a different recipient");
   await button("Check outcome for "+teacher).listeners.click();
   await say("Review my professor draft");
 }
 rows.push({mode,outcome,beforeSwitch,afterSwitch,noDispatch,messages:calls.filter(q=>q.message_body),
   recovered:chat.textContent.includes("synthetic-receipt"),reprepare:Boolean(button("Prepare this wording for Gmail review"))});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 5)
        for row in rows:
            with self.subTest(mode=row["mode"]):
                continuing = row["mode"] in ("continue", "canvas")
                self.assertTrue(row["outcome"])
                self.assertTrue(row["beforeSwitch"])
                self.assertTrue(row["noDispatch"])
                self.assertEqual(row["afterSwitch"], continuing)
                self.assertEqual(row["recovered"], continuing)
                self.assertFalse(row["reprepare"])
                original, *receipts = row["messages"]
                self.assertNotIn("draft_outcome_only", original)
                if continuing:
                    self.assertEqual(receipts, [dict(original, draft_outcome_only=True)])
                else:
                    self.assertEqual(receipts, [])


    def test_saved_canvas_example_inserts_without_access_and_opens_local_list_only_on_submit(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const mode of ["canvas","empty","unavailable","stale","late-valid","late-unavailable","workspace","web"]){
   const calls=[], started=deferred(), pending=deferred();
   const listing={profile:"canvas-saved-assignments-v1",origin:"https://school.example.test",
     items:[{ticket:"a".repeat(32),title:"Reviewed assignment",course_id:"82",assignment_id:"11",
       due_state:"value",due_at:"2030-12-03T14:30:00Z",planning_reviewed:false,planning_summary:null}],
     next_ticket:null};
   const bridge={messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(q.canvas_action!=="saved-assignments")return null;
     if(mode.startsWith("late-")){started.resolve();return pending.promise;}
     if(mode==="unavailable"||mode==="stale")return null;
     return mode==="empty"?{...listing,items:[]}:listing;
   }}}};
   const p=await boot(mode==="web"?null:bridge,mode==="workspace"?"google-workspace workspace-gmail-inbox":"canvas");
   if(mode!=="web") await p.get("skip-account-setup").listeners.click();
   const field=p.get("chat-text"), chat=p.get("chat-transcript"), walk=n=>[n,...n.children.flatMap(walk)];
   field.value="What can you do?";
   await p.run("sendChat({preventDefault(){}})");
   p.handlers["canvas-connection-options"]=()=>({status:"canvas-connection-options",
     profile:"native-canvas-connection-options-v1",canvas_origin:"https://school.example.test",
     browser_reader:"unavailable",api_connection:"publisher-configured"});
   const insert=walk(chat).find(n=>n.textContent==="Insert saved Canvas assignments example"&&n.listeners.click);
   let kept=null,inserted=null,before=null;
   if(insert){
     field.value="Keep this unfinished request";
     await insert.listeners.click();
     kept=field.value;
     field.value="";
     await insert.listeners.click();
     inserted=field.value;
     before=calls.slice();
     const review=p.run("sendChat({preventDefault(){}})");
     if(mode.startsWith("late-")){
       await started.promise;
       await p.get("open-account-setup").listeners.click();
       await p.get("skip-account-setup").listeners.click();
       pending.resolve(mode==="late-valid"?listing:null);
     }
     await review;
   }
   const options=walk(chat).find(n=>n.textContent==="Show Canvas connection options"&&n.listeners.click);
   const beforeOptions=p.calls.filter(q=>q.cmd==="canvas-connection-options").length;
   if(mode==="stale"){
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
   }
   await options?.listeners.click();
   rows.push({mode,offered:Boolean(insert),kept,inserted,before,calls,shown:chat.textContent.includes("Reviewed assignment"),
     empty:chat.textContent.includes("There are no saved assignments"),options:Boolean(options),beforeOptions,
     afterOptions:p.calls.filter(q=>q.cmd==="canvas-connection-options").length,
     site:chat.textContent.includes("Configured Canvas site: https://school.example.test")});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 8)
        for row in rows:
            with self.subTest(mode=row["mode"]):
                available = row["mode"] not in ("workspace", "web")
                self.assertEqual(row["offered"], available)
                self.assertEqual(row["shown"], row["mode"] == "canvas")
                self.assertEqual(row["empty"], row["mode"] == "empty")
                self.assertEqual(row["options"], row["mode"] in ("unavailable", "stale"))
                self.assertEqual(row["beforeOptions"], 0)
                self.assertEqual(row["afterOptions"], int(row["mode"] == "unavailable"))
                self.assertEqual(row["site"], row["mode"] == "unavailable")
                self.assertEqual(row["calls"], [{"canvas_action": "saved-assignments"}] if available else [])
                if available:
                    self.assertEqual(row["kept"], "Keep this unfinished request")
                    self.assertEqual(row["inserted"], "Show saved Canvas assignments")
                    self.assertEqual(row["before"], [])


    def test_workspace_setup_return_rechecks_exact_requested_preview_on_explicit_resume(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const mode of ["label","calendar","declined","unrelated","stale-setup","clear-chat","new-calendar","new-inbox"]){
   const calls=[];
   let connected=false;
   const inbox=!["calendar","new-calendar"].includes(mode);
   const purpose=inbox?"gmail-inbox":"calendar-read";
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(q.workspace_action==="status")return connected
       ? {phase:"connected",email:"student@example.test",generation:9,requested_purposes:[purpose],granted_purposes:[purpose]}
       : {phase:"disconnected"};
     if(q.workspace_action==="preview-inbox-label")return {phase:"preview-canceled"};
     if(q.workspace_action==="read-calendar-day")return {phase:"preview-canceled"};
   }}}},"google-workspace workspace-"+purpose);
   await p.get("skip-account-setup").listeners.click();
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   const chat=p.get("chat-transcript"), walk=n=>[n,...n.children.flatMap(walk)];
   const button=label=>walk(chat).findLast(n=>n.textContent===label&&n.listeners.click);
   const expectedDay=inbox?null:p.run('resolveGoogleCalendarDay("tomorrow")');
   await say(inbox?"Find in my Gmail label “Course work”: exam":"Show my Google Calendar tomorrow");
   const open=button("Open Google Workspace setup");
   if(mode==="unrelated") await p.get("open-account-setup").listeners.click();
   else await open.listeners.click();
   connected=mode!=="declined";
   await p.get("skip-account-setup").listeners.click();
   const resume=button(inbox?"Resume Gmail preview":"Resume Calendar preview");
   if(mode==="stale-setup"){
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
   }
   if(mode==="clear-chat")await p.run("clearChat()");
   if(mode==="new-calendar") await say("Show my Google Calendar");
   if(mode==="new-inbox")await say("Preview my Gmail inbox");
   const retiredBeforeClick=Boolean(resume?.disabled);
   const before=calls.length;
   await resume?.listeners.click();
   const afterResume=calls.slice(before);
   const review=walk(chat).findLast(n=>n.listeners.click&&
     (inbox?n.textContent==="Review Gmail label selection":/^Review Calendar for \d{4}-\d{2}-\d{2}$/.test(n.textContent)));
   await review?.listeners.click();
   rows.push({mode,expectedDay,retiredBeforeClick,offered:Boolean(resume),afterResume,review:Boolean(review),request:calls.at(-1),
     preApproval:calls.slice(0,before).every(q=>q.workspace_action==="status"||q.cancel===true)});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 8)
        for row in rows:
            with self.subTest(mode=row["mode"]):
                mode = row["mode"]
                self.assertTrue(row["preApproval"])
                self.assertEqual(row["offered"], mode != "unrelated")
                self.assertEqual(row["retiredBeforeClick"], mode in ("stale-setup", "clear-chat", "new-calendar", "new-inbox"))
                self.assertEqual(row["afterResume"], [] if mode in ("unrelated", "stale-setup", "clear-chat", "new-calendar", "new-inbox") else [{"workspace_action": "status"}])
                self.assertEqual(row["review"], mode in ("label", "calendar"))
                if mode == "label":
                    self.assertEqual(row["request"], dict(workspace_action="preview-inbox-label",
                        workspace_generation=9, workspace_account="student@example.test", requested_label="Course work"))
                if mode == "calendar":
                    self.assertEqual(row["request"]["workspace_action"], "read-calendar-day")
                    self.assertEqual(row["request"]["workspace_generation"], 9)
                    self.assertEqual(row["request"]["workspace_account"], "student@example.test")
                    self.assertEqual(row["request"]["day"], row["expectedDay"])
                    self.assertRegex(row["expectedDay"], r"^\d{4}-\d{2}-\d{2}$")


    def test_workspace_unapproved_preview_control_retires_when_its_review_is_replaced(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const mode of ["calendar","inbox","setup","clear","other-purpose","same-status","account-change","generation-change","missing-grant","label-expired"]){
   const calls=[];
   let email="student@example.test",generation=6,calendarGrant=true;
   const purposes=["calendar-read","gmail-inbox"];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(q.workspace_action==="status")return {phase:"connected",email,generation,
       requested_purposes:purposes,granted_purposes:calendarGrant?purposes:["gmail-inbox"]};
     if(q.workspace_action)return {phase:"preview-canceled"};
   }}}},"google-workspace workspace-calendar-read workspace-gmail-inbox");
   await p.get("skip-account-setup").listeners.click();
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   const chat=p.get("chat-transcript"), walk=n=>[n,...n.children.flatMap(walk)];
   const button=label=>walk(chat).findLast(n=>n.textContent===label&&n.listeners.click);
   const inbox=mode==="inbox",expired=mode==="label-expired";
   await say(expired?"Preview Gmail label: Course work":inbox?"Preview my Gmail inbox":"Show my Google Calendar");
   const previous=button(expired?"Review Gmail label selection":inbox?"Review Gmail inbox headers":"Review the next 24 hours");
   if(expired)p.timers.at(-1)();
   if(mode==="calendar")await say("Show my Google Calendar tomorrow");
   if(mode==="inbox"||mode==="other-purpose")await say("Preview Gmail label: Course work");
   if(mode==="setup"){
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
   }
   if(mode==="clear")await p.run("clearChat()");
   if(mode==="account-change")email="replacement@example.test";
   if(mode==="generation-change")generation++;
   if(mode==="missing-grant")calendarGrant=false;
   if(["same-status","account-change","generation-change","missing-grant"].includes(mode))
     await say("Check Gmail inbox status");
   const disabled=previous.disabled;
   const before=calls.length;
   await previous.listeners.click();
   const past=calls.slice(before);
   const current=mode==="calendar"?walk(chat).findLast(n=>n.listeners.click&&n.textContent.startsWith("Review Calendar for ")):
     inbox?button("Review Gmail label selection"):null;
   await current?.listeners.click();
   await current?.listeners.click();
   rows.push({mode,disabled,past,current:Boolean(current),currentCalls:calls.slice(before+past.length)});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 10)
        for row in rows:
            with self.subTest(mode=row["mode"]):
                mode = row["mode"]
                stays_current = mode in ("other-purpose", "same-status")
                self.assertEqual(row["disabled"], not stays_current)
                if stays_current:
                    self.assertEqual([call["workspace_action"] for call in row["past"]], ["read-calendar"])
                else:
                    self.assertEqual(row["past"], [])
                self.assertEqual(row["current"], mode in ("calendar", "inbox"))
                if mode in ("calendar", "inbox"):
                    action, = row["currentCalls"]
                    self.assertEqual(action["workspace_action"], "read-calendar-day" if mode == "calendar" else "preview-inbox-label")
                    self.assertEqual(action["workspace_account"], "student@example.test")
                    self.assertEqual(action["workspace_generation"], 6)


    def test_workspace_calendar_briefing_controls_retire_after_observed_account_drift(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const mode of ["same","generation","account","grant","unknown","new-calendar","setup","clear","in-flight"]){
   let email="student@example.test",generation=6,granted=true,available=true;
   const day="2030-03-10";
   const statusReply=deferred(),planReply=deferred(),started=deferred();
   let holdStatus=false;
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     if(q.workspace_action==="status")return holdStatus?statusReply.promise:available ?
       {phase:"connected",email,generation,requested_purposes:["calendar-read","gmail-inbox"],
        granted_purposes:granted?["calendar-read","gmail-inbox"]:["gmail-inbox"]} : {phase:"disconnected"};
     if(q.workspace_action==="read-calendar-day-for-plan")return {
       profile:"workspace-calendar-preview-v1", account_label:email,usable_complete:true,requested_day:day,
       day_zone:"America/Chicago", start:day+"T06:00:00Z",end:"2030-03-11T05:00:00Z",
       rows:[{title:"Window fixture",blocks_time:true,timing:{kind:"instant",start:day+"T15:00:00Z",end:day+"T16:00:00Z"}}]};
   }}}},"google-workspace workspace-calendar-read workspace-gmail-inbox");
   await p.get("skip-account-setup").listeners.click();
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const button=label=>walk(chat).findLast(n=>n.textContent===label&&n.listeners.click);
   await say("Show my daily briefing with Google Calendar "+day);
   await button("Review Calendar for "+day).listeners.click();
   const briefing=button("Show beside my daily briefing");
   const comparison=button("Compare with my reviewed plan");
   if(mode==="generation")generation++;
   if(mode==="account")email="replacement@example.test";
   if(mode==="grant")granted=false;
   if(mode==="unknown")available=false;
   if(["same","generation","account","grant","unknown"].includes(mode)) await say("Check Gmail inbox status");
   if(mode==="new-calendar")await say("Show my Google Calendar");
   if(mode==="setup"){
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
   }
   if(mode==="clear")await p.run("clearChat()");
   if(mode==="in-flight"){
     await say("Show account access");
     holdStatus=true;
     const checking=button("Check Gmail inbox status").listeners.click();
     p.handlers["reviewed-plan-on-date"]=()=>{started.resolve();return planReply.promise;};
     const building=briefing.listeners.click();
     await started.promise;
     statusReply.resolve({phase:"connected",email,generation:generation+1,
       requested_purposes:["calendar-read","gmail-inbox"],granted_purposes:["calendar-read","gmail-inbox"]});
     await checking;
     const transcriptBefore=chat.textContent;
     planReply.resolve({});
     await building;
     if(chat.textContent!==transcriptBefore)throw Error("late plan published after its Calendar binding changed");
   }
   const disabled=briefing.disabled&&comparison.disabled;
   const before=p.calls.length;
   await briefing.listeners.click();
   await comparison.listeners.click();
   rows.push({mode,disabled,commands:p.calls.slice(before).map(q=>q.cmd)});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 9)
        for row in rows:
            with self.subTest(mode=row["mode"]):
                current = row["mode"] == "same"
                self.assertEqual(row["disabled"], not current)
                self.assertEqual(row["commands"], ["reviewed-plan-on-date"] * 2 if current else [])


    def test_workspace_inbox_can_filter_approved_headers_and_retires_stale_local_controls(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const mode of ["current","empty","invalid-row","foreign","setup","expired","drift","other-preview"]){
   const calls=[];
   let generation=4;
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(q.workspace_action==="status")return {phase:"connected",email:"student@example.test",generation,
       requested_purposes:["gmail-inbox"],granted_purposes:["gmail-inbox"]};
     if(q.workspace_action==="preview-inbox")return {
       profile:"gmail-inbox-header-preview-v1",account_label:mode==="foreign"?"other@example.test":"student@example.test",
       usable_complete:mode!=="empty",rows:mode==="empty"?[]:[
         {internal_date:"2030-03-10T15:00:00Z",from_header:"Fixture Sender",subject_header:"Exam review",
           ...(mode==="invalid-row"?{message_body:"private body canary"}:{})}]};
   }}}},"google-workspace workspace-gmail-inbox");
   await p.get("skip-account-setup").listeners.click();
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const button=label=>walk(chat).findLast(n=>n.textContent===label&&n.listeners.click);
   await say("Preview my Gmail inbox");
   await button("Review Gmail inbox headers").listeners.click();
   const plan=button("Show my reviewed plan");
   const admitted=chat.textContent.includes("Exam review");
   const empty=chat.textContent.includes("No headers were returned");
   if(mode==="setup"){
     await p.get("open-account-setup").listeners.click();
     await p.get("skip-account-setup").listeners.click();
   }
   if(mode==="expired"&&plan)p.timers.at(-1)();
   if(mode==="drift"){generation++;await say("Check Gmail inbox status");}
   if(mode==="other-preview")await say("Preview Gmail label: Course work");
   const before=calls.length;
   await say("Find in Gmail preview: Exam");
   await plan?.listeners.click();
   rows.push({mode,admitted,empty,filter:chat.textContent.includes("Matching Gmail headers"),disabled:plan?.disabled??null,
     bridge:calls.slice(before),bodyVisible:chat.textContent.includes("private body canary"),
     planCalls:p.calls.filter(q=>q.cmd==="reviewed-day-plan").length});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 8)
        for row in rows:
            with self.subTest(mode=row["mode"]):
                mode = row["mode"]
                self.assertEqual(row["admitted"], mode not in ("empty", "invalid-row", "foreign"))
                self.assertEqual(row["empty"], mode == "empty")
                self.assertEqual(row["filter"], mode in ("current", "empty"))
                self.assertEqual(row["planCalls"], int(mode == "current"))
                self.assertFalse(row["bodyVisible"])
                self.assertEqual(row["bridge"], [])
                if mode in ("setup", "expired", "drift", "other-preview"):
                    self.assertTrue(row["disabled"])


    def test_workspace_inflight_preview_requires_the_current_review_after_status(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const source of ["inbox","label","calendar"]) for(const change of ["same","generation","account","grant","disconnected"]){
   const calendar=source==="calendar",label=source==="label";
   const statuses=deferred(),release=deferred(),readStarted=deferred();
   const calls=[],account="student@example.test", purposes=["gmail-inbox","calendar-read"];
   let holdStatus=false;
   const status=generation=>({phase:"connected",email:account,generation,requested_purposes:purposes,granted_purposes:purposes});
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(q.workspace_action==="status")return holdStatus?statuses.promise:status(7);
     readStarted.resolve();
     return release.promise;
   }}}},"google-workspace workspace-gmail-inbox workspace-calendar-read");
   await p.get("skip-account-setup").listeners.click();
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const button=label=>walk(chat).findLast(n=>n.textContent===label&&n.listeners.click);
   await say(calendar?"Show my Google Calendar":label?"Preview Gmail label: Seminar":"Preview my Gmail inbox");
   await say("Show account access");
   holdStatus=true;
   const check=button(calendar?"Check Gmail inbox status":"Check Google Calendar status").listeners.click();
   const read=button(calendar?"Review the next 24 hours":label?"Review Gmail label selection":"Review Gmail inbox headers").listeners.click();
   await readStarted.promise;
   const other=calendar?"gmail-inbox":"calendar-read";
   statuses.resolve(change==="disconnected"?{phase:"disconnected"}:{
     ...status(change==="generation"?8:7),
     ...(change==="account"?{email:"replacement@example.test"}:{}),
     ...(change==="grant"?{granted_purposes:[other]}:{})
   });
   await check;
   release.resolve(calendar?{profile:"workspace-calendar-preview-v1",account_label:account,usable_complete:true,
     rows:[{title:"Late event fixture",timing:{kind:"instant",start:"2030-03-10T15:00:00Z",end:"2030-03-10T16:00:00Z"}}]}:{profile:label?"gmail-label-header-preview-v1":"gmail-inbox-header-preview-v1",
     account_label:account,usable_complete:true,...(label?{label_name:"Seminar"}:{}),
     rows:[{internal_date:"2030-03-10T15:00:00Z",from_header:"Synthetic sender",subject_header:"Late header fixture"}]});
   await read;
   await say("Find in Gmail preview: fixture");
   rows.push({source,change,visible:chat.textContent.includes(calendar?"Late event fixture":"Late header fixture"),filter:chat.textContent.includes("Matching Gmail headers"),
     reads:calls.filter(q=>q.workspace_action?.startsWith("preview")||q.workspace_action==="read-calendar").length,busy:p.run("chatBusy")});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 15)
        for row in rows:
            with self.subTest(source=row["source"], change=row["change"]):
                current = row["change"] == "same"
                self.assertEqual(row["visible"], current)
                self.assertEqual(row["filter"], current and row["source"] != "calendar")
                self.assertEqual(row["reads"], 1)
                self.assertFalse(row["busy"])


    def test_workspace_calendar_status_started_before_read_also_retires_its_followups_after_delivery(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const change of ["same","generation","account","grant","replacement"]){
   const statusReply=deferred();
   let holdStatus=false;
   const account="student@example.test", scopes=["calendar-read","gmail-inbox"];
   const status=(generation=6)=>({phase:"connected",email:account,generation,requested_purposes:scopes,granted_purposes:scopes});
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     if(q.workspace_action==="status")return holdStatus?statusReply.promise:status();
     return {profile:"workspace-calendar-preview-v1",account_label:account,usable_complete:true,requested_day:"2030-03-10",
       day_zone:"America/Chicago",start:"2030-03-10T06:00:00Z",end:"2030-03-11T05:00:00Z",
       rows:[{title:"Synthetic reviewed Calendar event",blocks_time:true,timing:{
         kind:"instant",start:"2030-03-10T15:00:00Z",end:"2030-03-10T16:00:00Z"}}]};
   }}}},"google-workspace workspace-calendar-read workspace-gmail-inbox");
   await p.get("skip-account-setup").listeners.click();
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const button=name=>walk(chat).findLast(n=>n.textContent===name&&n.listeners.click);
   await say("Show my daily briefing with Google Calendar 2030-03-10");
   await say("Show account access");
   holdStatus=true;
   const pending=button("Check Gmail inbox status").listeners.click();
   await button("Review Calendar for 2030-03-10").listeners.click();
   const old=button("Show beside my daily briefing");
   if(change==="replacement"){
     holdStatus=false;
     await say("Show my daily briefing with Google Calendar 2030-03-10");
     await button("Review Calendar for 2030-03-10").listeners.click();
   }
   const briefing=button("Show beside my daily briefing"),compare=button("Compare with my reviewed plan");
   statusReply.resolve({...status(["generation","replacement"].includes(change)?7:6),
     ...(change==="account"?{email:"replacement@example.test"}:{}),
     ...(change==="grant"?{granted_purposes:["gmail-inbox"]}:{})});
   await pending;
   const disabled=briefing.disabled&&compare.disabled;
   const before=p.calls.length;
   await briefing.listeners.click();
   await compare.listeners.click();
   rows.push({change,disabled,olderDisabled:old.disabled,requests:p.calls.slice(before).map(q=>q.cmd),busy:p.run("chatBusy")});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 5)
        for row in rows:
            with self.subTest(change=row["change"]):
                current = row["change"] in ("same", "replacement")
                self.assertEqual(row["disabled"], not current)
                self.assertEqual(row["requests"], ["reviewed-plan-on-date"] * 2 if current else [])
                if row["change"] == "replacement":
                    self.assertTrue(row["olderDisabled"])
                self.assertFalse(row["busy"])


    def test_canvas_transition_retires_local_professor_recipient_and_keeps_wording(self):
        rows = self.run_script(r"""

 const results=[];
 for(const mode of ["initial","transition"]){
   const origin="https://school.example.test", calls=[];
   const oldTicket="a".repeat(32), freshTicket="b".repeat(32);
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(request){
     calls.push(request);
     if(request.course_clue){
       const fresh=request.course_clue==="BUS";
       return {profile:"canvas-discover-courses-v1",origin,course_clue:request.course_clue,coverage_complete:false,
         matches:[fresh ? {course_id:"41",code:"BUS",name:"Business"}:{course_id:"82",code:"ACCT",name:"Accounting"}]};
     }
     if(request.syllabus_course_id){
       const fresh=request.syllabus_course_id==="41";
       return {profile:"canvas-discover-syllabus-v1",origin,course_id:request.syllabus_course_id,contacts:[],
         resource_sha256:"e".repeat(64),draft_ticket:fresh?freshTicket:oldTicket,student_sections:["3"],
         teachers:[{name:fresh?"New Instructor":"Old Instructor",address:fresh?"new@example.test":"old@example.test",section_id:"3"}]};
     }
     if(request.message_body && request.draft_local_only && request.draft_ticket===freshTicket){
       return {profile:"canvas-local-professor-draft-v1",to:"new@example.test",subject:request.message_subject,
         body:request.message_body,course_id:"41"};
     }
     if(request.workspace_action==="status")return {phase:"connected",email:"reader@example.test",generation:4,
       requested_purposes:["gmail-inbox","gmail-send","calendar-read"],granted_purposes:["gmail-inbox","gmail-send","calendar-read"]};
     return null;
   }}}},"canvas google-workspace workspace-gmail-inbox workspace-gmail-send workspace-calendar-read");
   await p.get("skip-account-setup").listeners.click();
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   const chat=p.get("chat-transcript"), walk=n=>[n,...n.children.flatMap(walk)];
   const button=label=>walk(chat).findLast(n=>n.textContent===label&&n.listeners.click);
   await say("Email my ACCT professor with subject “Initial subject” and message “Initial body”");
   await button("ACCT · Accounting").listeners.click();
   await button("Draft to Old Instructor <old@example.test> · Section 3").listeners.click();
   const oldReview=button("Review local draft");
   await say("Professor draft subject: Revised subject");
   await say("Professor draft body: Body reviewed after switching.");
   const before=calls.length;
   p.run("window.dispatchEvent({type:'imperium-canvas-connection-changed',detail:{initial:"+(mode==="initial")+"}})");
   const retired=oldReview.disabled;
   const reusable=button("Reuse wording in a new local draft");
   if(mode==="transition")await oldReview.listeners.click();
   await reusable?.listeners.click();
   results.push({mode,retired,reusable:Boolean(reusable),calls:calls.slice(before),prompt:p.run("pendingProfessorCourse")});

 }
 process.stdout.write(JSON.stringify(results));
""")
        self.assertEqual(len(rows), 2)
        for row in rows:
            with self.subTest(mode=row["mode"]):
                changed = row["mode"] == "transition"
                self.assertEqual(row["retired"], changed)
                self.assertEqual(row["reusable"], changed)
                self.assertEqual(row["calls"], [])
                if changed:
                    self.assertEqual(row["prompt"]["topic"], "Revised subject")
                    self.assertEqual(row["prompt"]["wording"], "Body reviewed after switching.")
                    self.assertIs(row["prompt"]["draftOnly"], True)
                else:
                    self.assertIsNone(row["prompt"])


    def test_local_kept_professor_draft_refuses_stale_canvas_after_general_review(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const mode of ["initial","stale-local","stale-receipt"]){
   const origin="https://school.example.test", native=deferred(), started=deferred(), calls=[];
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(q.course_clue)return {profile:"canvas-discover-courses-v1",origin,course_clue:q.course_clue,
       coverage_complete:false,matches:[{course_id:"82",code:"ACCT",name:"Accounting"}]};
     if(q.syllabus_course_id)return {profile:"canvas-discover-syllabus-v1",origin,course_id:"82",contacts:[],
       resource_sha256:"a".repeat(64),draft_ticket:"c".repeat(32),student_sections:["3"],
       teachers:[{name:"Instructor",address:"old@example.test",section_id:"3"}]};
     if(q.message_body){started.resolve(q);return native.promise;}
     return null;
   }}}},"canvas");
   await p.get("skip-account-setup").listeners.click();
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const button=label=>walk(chat).findLast(n=>n._text===label && n.listeners.click);
   await say("Email my ACCT professor with subject “Office hours” and message “Can we meet?”");
   await button("ACCT · Accounting").listeners.click();
   await button("Draft to Instructor <old@example.test> · Section 3").listeners.click();
   const pending=say("Review my professor draft");
   const q=await started.promise;
   p.run("window.dispatchEvent({type:'imperium-canvas-connection-changed',detail:{initial:"+(mode==="initial")+"}})");
   native.resolve(mode==="stale-receipt" ?
     {profile:"canvas-gmail-send-result-v1",status:"gmail-accepted",receipt:"synthetic-receipt"} :
     {profile:"canvas-local-professor-draft-v1",to:"old@example.test",course_id:"82",
      subject:q.message_subject,body:q.message_body});
   await pending;
   const kept=chat.textContent.includes("Local email draft");
   const receipt=chat.textContent.includes("Gmail accepted the email. Message ID: synthetic-receipt");
   await button("Reuse wording in a new local draft")?.listeners.click();
   const prompt=p.run("pendingProfessorCourse");
   rows.push({mode,kept,receipt,prompt,calls,busy:p.run("chatBusy"),localOnly:Boolean(q.draft_local_only)});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual([row['mode'] for row in rows], ['initial', 'stale-local', 'stale-receipt'])
        for row in rows:
            with self.subTest(mode=row['mode']):
                self.assertEqual(row['kept'], row['mode'] == 'initial')
                self.assertEqual(row['receipt'], row['mode'] == 'stale-receipt')
                self.assertFalse(row['busy'])
                self.assertFalse(row['localOnly'])
                self.assertEqual(len(row['calls']), 3)
                if row['mode'] == 'stale-local':
                    self.assertEqual(row['prompt']['topic'], 'Office hours')
                    self.assertEqual(row['prompt']['wording'], 'Can we meet?')
                    self.assertIs(row['prompt']['draftOnly'], True)
                elif row['mode'] == 'stale-receipt':
                    self.assertIsNone(row['prompt'])

    def test_canvas_expiry_preserves_only_the_exact_uncertain_professor_receipt(self):
        rows = self.run_script(r"""


 const rows=[];
 for(const mode of ["initial","transition"]){
 const origin="https://school.example.test",calls=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
   calls.push(q);
   if(q.course_clue)return {profile:"canvas-discover-courses-v1",course_clue:"ACCT",origin,
     matches:[{course_id:"82",code:"ACCT",name:"Accounting"}],coverage_complete:false};
   if(q.syllabus_course_id)return {profile:"canvas-discover-syllabus-v1",origin,course_id:"82",contacts:[],
     resource_sha256:"e".repeat(64),draft_ticket:"c".repeat(32),teachers:[
        {name:"Instructor",address:"teacher@example.test",section_id:"3"},
        {name:"Alternate",address:"alternate@example.test",section_id:"4"}],student_sections:["3"]};
   if(q.canvas_action==="saved-assignments")return {
     profile:"canvas-saved-assignments-v1",origin,items:[],next_ticket:null};
   if(q.message_body)return q.draft_outcome_only
     ? {profile:"canvas-gmail-send-result-v1",status:"gmail-already-accepted",receipt:"synthetic-receipt"}
     : {profile:"canvas-gmail-send-result-v1",status:"outcome-unknown"};
   if(q.workspace_action==="status")return {phase:"connected",email:"reader@example.test",generation:9,
     requested_purposes:["gmail-inbox","gmail-send"],granted_purposes:["gmail-inbox","gmail-send"]};
 }}}},"canvas google-workspace workspace-gmail-inbox workspace-gmail-send");
 await p.get("skip-account-setup").listeners.click();
 const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
 const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
 const button=name=>walk(chat).findLast(n=>n._text===name&&n.listeners.click);
 const course="ACCT · Accounting",teacher="Instructor <teacher@example.test> · Section 3";
 await say("Email my ACCT professor with subject “Office hours” and message “Can we meet?”");
 await button(course).listeners.click();await button("Draft to "+teacher).listeners.click();
 await say("Review my professor draft");
 await say("Recheck saved Gmail outcome");await say("Course: ACCT");
 await button(course).listeners.click();await button("Check outcome for "+teacher).listeners.click();
 await button("Recheck saved Gmail outcome").listeners.click();
 await say("Course: ACCT");
 await button(course).listeners.click();
 await button("Check outcome for "+teacher).listeners.click();
 const old=button("Review saved Gmail outcome");
 const before=calls.length;
 p.run("window.dispatchEvent({type:'imperium-canvas-connection-changed',detail:{initial:"+(mode==="initial")+"}})");
 const changed=mode==="transition";
 if(changed)await old.listeners.click();
 const status=p.run("pendingProfessorRecovery?.outcomeOnly===true");
 if(changed)await button("Recheck saved Gmail outcome").listeners.click();
 const final=p.run("pendingProfessorCourse?.draftOnly")??null;
 rows.push({mode,disabled:old.disabled,status,final,review:calls.filter(q=>q.message_body).length,dispatch:calls.slice(before)});

 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 2)
        for row in rows:
            with self.subTest(mode=row["mode"]):
                changed = row["mode"] == "transition"
                self.assertEqual(row["disabled"], changed)
                self.assertEqual(row["status"], changed)
                self.assertEqual(row["final"], {"type": "outcome", "recipient": "teacher@example.test"} if changed else None)
                self.assertEqual(row["review"], 1)
                self.assertEqual(row["dispatch"], [])


    def test_canvas_access_notice_retires_local_professor_lookups_without_redoing_them(self):
        rows = self.run_script(r"""
 const rows=[];
 for(const mode of ["initial","course","visible","syllabus"]){
   const origin="https://school.example.test", calls=[];
   const nativeStarted=deferred(),nativeResult=deferred();
   const course=q=>({profile:"canvas-discover-courses-v1",origin,course_clue:q.course_clue,
     coverage_complete:false,matches:[{course_id:q.course_clue==="BUS"?"41":"82",code:q.course_clue,name:"Fixture course"}]});
   const syllabus={profile:"canvas-discover-syllabus-v1",origin,course_id:"82",contacts:[],draft_ticket:"b".repeat(32),
     resource_sha256:"c".repeat(64),teachers:[{name:"Fixture Instructor",address:"teacher@example.test",section_id:"3"}],student_sections:["3"]};
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     calls.push(q);
     if(q.course_clue==="ACCT"&&["initial","course"].includes(mode)){nativeStarted.resolve();return nativeResult.promise;}
     if(q.course_clue)return course(q);
     if(q.syllabus_course_id && mode==="syllabus"){nativeStarted.resolve();return nativeResult.promise;}
     if(q.syllabus_course_id)return syllabus;
   }}}},"canvas");
   await p.get("skip-account-setup").listeners.click();
   const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
   const chat=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const button=label=>walk(chat).findLast(n=>n.textContent===label&&n.listeners.click);
   const signal=initial=>p.run("window.dispatchEvent({type:'imperium-canvas-connection-changed',detail:{initial:"+initial+"}})");
   const first=say("Email my ACCT professor with subject “Hours” and message “Could we meet?”");
   if(["initial","course"].includes(mode)){
     await nativeStarted.promise;
     signal(mode==="initial");
     nativeResult.resolve(course({course_clue:"ACCT"}));
   }
   await first;
   const oldChoice=button("ACCT · Fixture course");
   if(mode==="visible"){
     signal(false);
     await oldChoice.listeners.click();
   }
   if(mode==="syllabus"){
     const pending=oldChoice.listeners.click();
     await nativeStarted.promise;
     signal(false);
     nativeResult.resolve(syllabus);
     await pending;
   }
   const already=calls.slice();
   const teacherBefore=Boolean(button("Draft to Fixture Instructor <teacher@example.test> · Section 3"));
   const oldDisabled=Boolean(oldChoice?.disabled);
   const prompt=p.run("pendingProfessorCourse");
   if(mode!=="initial")await say("Course: BUS");
   rows.push({mode,already,teacherBefore,prompt,oldDisabled,calls,fresh:Boolean(button("BUS · Fixture course"))});
 }
 process.stdout.write(JSON.stringify(rows));
""")
        self.assertEqual(len(rows), 4)
        for row in rows:
            with self.subTest(mode=row["mode"]):
                mode = row["mode"]
                first = [{"course_clue": "ACCT"}]
                if mode == "syllabus":
                    first.append({"syllabus_course_id": "82"})
                self.assertEqual(row["already"], first)
                self.assertFalse(row["teacherBefore"])
                self.assertEqual(row["oldDisabled"], mode in ("visible", "syllabus"))
                if mode == "initial":
                    self.assertIsNone(row["prompt"])
                    self.assertFalse(row["fresh"])
                else:
                    self.assertEqual(row["prompt"]["topic"], "Hours")
                    self.assertEqual(row["prompt"]["wording"], "Could we meet?")
                    self.assertEqual(row["calls"], first + [{"course_clue": "BUS"}])
                    self.assertTrue(row["fresh"])


if __name__=='__main__':unittest.main()
