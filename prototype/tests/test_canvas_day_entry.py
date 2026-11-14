"""The main day plan and chat help expose optional account-bound actions."""
import json
from pathlib import Path
import subprocess
import unittest

from tests.test_chat_start import _DRIVER


class CanvasDayEntryTests(unittest.TestCase):
    def test_plain_day_plan_and_help_do_not_open_accounts_until_selected(self):
        script = Path(__file__).resolve().parents[1] / 'ui/app.js'
        driver = _DRIVER.split('(async()=>{')[0] + r"""
(async()=>{
 const results={};
 for(const mode of ["canvas","browser","gmail","retired","setup-before"]){
  const calls=[];
  const bridge=mode==="browser"?null:{messageHandlers:{canvasAssignment:{postMessage:q=>{
   calls.push(q);
   if(q.cancel)return null;
   return {profile:"canvas-saved-assignments-v1",origin:"https://school.example.test",next_ticket:null,items:[]};
  }}}};
  const flags=["canvas","retired","setup-before"].includes(mode)?"canvas google-calendar gmail":"gmail";
  const p=await boot(bridge,flags), t=p.get("chat-transcript");
  const walk=n=>[n,...n.children.flatMap(walk)];
  const find=text=>walk(t).find(n=>n.listeners.click && n.textContent===text);
  const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
  p.handlers["reviewed-day-plan"]=()=>({status:"answered",tool:"day.reviewed",authority:"read-only-tools",
    reply:"Synthetic plan",data:{coverage:"no reviewed rows selected"},effects:[]});
  await say("What can you do?");
  const help=t.textContent;
  await find("Show account access").listeners.click();
  await say("Organize my day");
  const before=calls.slice();
  const choose=find("Choose a saved Canvas assignment");
  const prefs=find("Review saved work windows"), beforePrefs=p.calls.map(q=>q.cmd);
  const empty={status:"planning-preference-list",profile:"explicit-absolute-work-preferences-launch-v2",
    store_epoch:"00000000-0000-4000-8000-000000000001",records:[],
    scope:"absolute-UTC-window; explicit selection required for every proposal",
    authority:"caller-entered-preference-only",model_use:false,automatic_use:false,effects:[],local_change:"none",
    target_id:null,retention:"At most 64 retained preferences including revoked and old-epoch rows. Revocation excludes retrieval; it does not purge bytes or reclaim capacity."};
  p.handlers["planning-preference-list"]=()=>empty;
  if(mode==="retired")await p.run("clearChat()");
  if(mode==="setup-before"){
   await p.get("open-account-setup").listeners.click();
   await p.get("skip-account-setup").listeners.click();
  }
  if(choose){await choose.listeners.click();await choose.listeners.click();}
  if(mode==="browser" || mode==="retired")await prefs.listeners.click();
  results[mode]={before,calls,help,choose:!!choose,beforePrefs,text:t.textContent,local:p.calls.map(q=>q.cmd)};
 }
 process.stdout.write(JSON.stringify(results));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
"""
        ran = subprocess.run(['node','-e',driver,str(script)],capture_output=True,text=True,timeout=10)
        self.assertEqual(ran.returncode,0,ran.stderr)
        for mode, row in json.loads(ran.stdout).items():
            with self.subTest(mode=mode):
                configured = mode in ('canvas','retired','setup-before')
                self.assertEqual(row['before'], [])
                self.assertEqual(row['choose'], configured)
                self.assertIn('Draft an email to my professor', row['help'])
                self.assertEqual('Read Google Calendar' in row['help'], configured)
                self.assertEqual(row['calls'], [dict(cancel=True)] if mode=='retired' else
                                 [dict(canvas_action='saved-assignments')] if mode=='canvas' else [])
                base=['model-status','reviewed-day-plan']
                self.assertEqual(row['beforePrefs'],base)
                if mode=='retired':base.append('chat-clear')
                elif mode=='browser':base.append('planning-preference-list')
                self.assertEqual(row['local'],base)
                self.assertEqual('No current saved planning preferences.' in row['text'],mode=='browser')
                self.assertEqual('There are no saved assignments' in row['text'], mode=='canvas')

    def test_day_comparison_counts_a_blocking_event_once_and_checks_all_work(self):
        script = Path(__file__).resolve().parents[1] / 'ui/app.js'
        driver = _DRIVER.split('(async()=>{')[0] + r"""
(async()=>{
 const results={};
 const date="2030-12-03T", start=date+"12:00:00Z", end="2030-12-04T12:00:00Z";
 const fixed={title:"Reviewed meeting",kind:"fixed",selected_canvas:false,start:date+"13:00:00Z",end:date+"14:00:00Z"};
 const selected=(from,to)=>({title:"Canvas work",kind:"work",selected_canvas:true,start:date+from,end:date+to});
 const event=(from,to)=>({title:"Calendar event",blocks_time:true,status:"confirmed",
   timing:{kind:"instant",start:date+from,end:date+to}});
 for(const mode of ["complete","outside","omitted","calendar-exclusion","calendar-partial","calendar-revisit","calendar-expired"]){
  const native=[];
  const p=await boot({messageHandlers:{canvasAssignment:{postMessage:q=>{
   native.push(q);
   if(q.calendar_action)return {profile:"calendar-primary-window-v1",account_label:"calendar@example.test",
     calendar_zone:"UTC",start,end:mode==="outside"?date+"13:30:00Z":end,
     usable_complete:mode!=="calendar-partial",
     ...(mode.startsWith("calendar-")?{calendar_receipt:"c".repeat(32)}:{}),
     candidates:mode==="outside"?[]:[event("12:55:00Z","14:05:00Z"),event("13:10:00Z","13:50:00Z")]};
   if(q.canvas_action)return {profile:"canvas-saved-assignments-v1",origin:"https://school.example.test",next_ticket:null,
    items:[{ticket:"a".repeat(32),title:"Canvas work",course_id:"82",assignment_id:"11",due_state:"null",due_at:null,
      planning_reviewed:true,planning_summary:{earliest:start,deadline:end,minutes:90,schedule_eligible:true}}]};
   return {profile:"canvas-saved-assignment-day-v1",ticket:q.saved_assignment_ticket,
     plan:{start,end,assignment_minutes:90,remaining_minutes:0,assignment_room:90,needs_review:false,notices:[],omitted_notices:0,other_notice_counts:{},unavailable_inputs:0,omitted_blocks:mode==="omitted"?1:0,
       ...(q.work_exclusion?{work_exclusion:q.work_exclusion}:{}),
       blocks:q.work_exclusion?[fixed,selected("14:05:00Z","15:35:00Z")]:[selected("12:30:00Z","13:00:00Z"),fixed,...(mode==="omitted"?[]:[selected("14:00:00Z","15:00:00Z")])]}};
  }}}},"canvas google-calendar");
  const transcript=p.get("chat-transcript"), walk=n=>[n,...n.children.flatMap(walk)];
  const button=label=>walk(transcript).find(n=>n.textContent===label && n.listeners.click);
  for(const prompt of ["Read Google Calendar","Show saved Canvas assignments"]){
   p.get("chat-text").value=prompt;await p.run("sendChat({preventDefault(){}})");
  }
  if(mode==="calendar-expired"){
   const review=button("Review a busy time from Google Calendar");
   await review.listeners.click();
   const time=button("Keep "+date+"12:55:00Z to "+date+"14:05:00Z free");
   p.run("Date=class extends Date{static now(){return new this().getTime()+121000;}}");
   await time.listeners.click();await flush();
   await button("Review for my day").listeners.click();await flush();
   await button("Compare with a reviewed Google Calendar window").listeners.click();
   results[mode]={native,text:transcript.textContent};
   continue;
  }
  if(["calendar-exclusion","calendar-partial"].includes(mode)){
   const review=button("Review a busy time from Google Calendar");
   if(review){
    await review.listeners.click();
    await button("Keep "+date+"12:55:00Z to "+date+"14:05:00Z free").listeners.click();
    await flush();
   }
   const count=native.length;
   const used=transcript.textContent.includes("reviewed Google Calendar time was used for this proposal only");
   if(review){
    p.get("chat-text").value="Show saved Canvas assignments";
    await p.run("sendChat({preventDefault(){}})");
   }
   const offeredAgain=walk(transcript).some(n=>n.textContent==="Review a busy time from Google Calendar" && n.listeners.click && !n.disabled);
   results[mode]={offered:!!review,native:native.slice(0,count),used,offeredAgain};
   continue;
  }
  await button("Review for my day").listeners.click();await flush();
  const compare=button("Compare with a reviewed Google Calendar window");
  const before=native.length;
  if(compare)await compare.listeners.click();
  const after=native.length;
  const reopen=button("Reopen assignments to review a busy time");
  if(reopen)await reopen.listeners.click();
  results[mode]={before,after,compare:!!compare,text:transcript.textContent,reopened:native.length-after};
 }
 process.stdout.write(JSON.stringify(results));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
"""
        ran = subprocess.run(['node','-e',driver,str(script)],capture_output=True,text=True,timeout=10)
        self.assertEqual(ran.returncode,0,ran.stderr)
        results=json.loads(ran.stdout)
        self.assertIn('1 returned blocking event overlaps',results['complete']['text'])
        self.assertIn('outside the reviewed Calendar window',results['outside']['text'])
        self.assertFalse(results['omitted']['compare'])
        selected=results.pop('calendar-exclusion')
        self.assertTrue(selected['offered'])
        self.assertTrue(selected['used'])
        self.assertFalse(selected['offeredAgain'])
        revisit=results.pop('calendar-revisit')
        self.assertIn('1 returned blocking event overlaps',revisit['text'])
        self.assertEqual(revisit['reopened'],1)
        self.assertEqual(selected['native'][-1],dict(saved_assignment_ticket='a'*32,saved_action='day',
            calendar_receipt='c'*32,work_exclusion=dict(start='2030-12-03T12:55:00Z',end='2030-12-03T14:05:00Z')))
        expired=results.pop('calendar-expired')
        self.assertIn('Review a current Google Calendar window first.',expired['text'])
        self.assertIn('1 returned blocking event overlaps',expired['text'])
        self.assertEqual(len(expired['native']),3)
        self.assertNotIn('calendar_receipt',expired['native'][-1])
        partial=results.pop('calendar-partial')
        self.assertFalse(partial['offered'])
        self.assertEqual(len(partial['native']),2)
        self.assertTrue(all(row['before']==row['after'] for row in results.values()))
