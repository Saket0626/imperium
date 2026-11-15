"""Explicit comparison of two already reviewed local chat projections."""
import json
from pathlib import Path
import subprocess
import unittest

from tests.test_chat_start import _DRIVER


class CanvasAssignmentCalendarComparisonTests(unittest.TestCase):
    def test_scoped_overlap_does_not_fetch_or_apply_anything(self):
        path = Path(__file__).resolve().parents[1] / 'ui/app.js'
        driver = _DRIVER.split('(async()=>{')[0] + r"""
(async()=>{
 const results={};
 for(const mode of ["overlap","partial","outside","stale","clear","switch","setup","no-calendar","microseconds","touching"]){
  const native=[];
  const start="2030-12-03T12:00:00Z", end="2030-12-03T13:00:00Z";
  const overlap={title:"Synthetic event title",status:"confirmed",blocks_time:true,
    timing:{kind:"instant",start:"2030-12-03T12:35:00Z",end:"2030-12-03T12:50:00Z"}};
  const bridge={messageHandlers:{canvasAssignment:{postMessage:q=>{
   native.push(q);
   if(q.cancel)return null;
   if(q.calendar_action==="disconnect")return {profile:"calendar-connection-status-v1",phase:"disconnected",message:"Disconnected."};
   if(q.calendar_action)return {profile:"calendar-primary-window-v1",account_label:"calendar@example.test",
     calendar_zone:"UTC",start:mode==="outside"?"2030-12-03T12:45:00Z":start,end,
     usable_complete:mode!=="partial",candidates:mode==="partial"?[]:
       ["microseconds","touching"].includes(mode)?[{...overlap,timing:{...overlap.timing,
         start:"2030-12-03T12:29:00Z",end:mode==="microseconds"?
           "2030-12-03T12:30:00.000001Z":"2030-12-03T12:30:00.000000Z"}}]:[
       overlap,{...overlap,blocks_time:false},
       {...overlap,timing:{...overlap.timing,start:"2030-12-03T12:05:00Z",end:"2030-12-03T12:30:00Z"}}]
       .filter(row=>mode!=="outside" || row.timing.end>"2030-12-03T12:45:00Z")};
   if(q.canvas_action)return {profile:"canvas-saved-assignments-v1",origin:"https://school.example.test",
     next_ticket:null,items:[{ticket:"a".repeat(32),title:"Synthetic assignment",course_id:"82",assignment_id:"11",
       due_state:"null",due_at:null,planning_reviewed:true,planning_summary:{earliest:"2030-12-03T12:30:00Z",
       deadline:end,minutes:30,schedule_eligible:true}}]};
   return {profile:"canvas-saved-assignment-proposal-v1",ticket:q.saved_assignment_ticket,
     start:q.start,end:q.end,block:{start:"2030-12-03T12:30:00Z",end},remaining_minutes:0};
  }}}};
  const p=await boot(bridge,"canvas google-calendar"), t=p.get("chat-transcript");
  const walk=n=>[n,...n.children.flatMap(walk)];
  const button=name=>walk(t).find(n=>n.listeners.click && n.textContent===name);
  const send=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
  p.run("Date.now=()=>1000000");
  if(mode!=="no-calendar")await send("Read Google Calendar");
  if(mode==="stale")p.run("Date.now=()=>1300001");
  await send("Show saved Canvas assignments");
  await button("Propose work in a window").listeners.click();
  const fields=walk(t).filter(n=>["2030-12-03T12:00:00Z","2030-12-03T17:00:00Z"].includes(n.placeholder));
  fields[0].value=start;fields[1].value=end;
  await button("Propose assignment work").listeners.click();await flush();
  const compare=button("Compare with a reviewed Google Calendar window");
  if(mode==="switch")await send("Disconnect Google Calendar");
  if(mode==="setup"){
   await p.get("open-account-setup").listeners.click();
   await p.get("skip-account-setup").listeners.click();
   await send("Read Google Calendar");
  }
  if(mode==="clear")await p.run("clearChat()");
  const before=native.length;
  await compare.listeners.click();await compare.listeners.click();await flush();
  results[mode]={before,after:native.length,text:t.textContent,local:p.calls.map(q=>q.cmd)};
 }
 process.stdout.write(JSON.stringify(results));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
"""
        ran = subprocess.run(['node', '-e', driver, str(path)], capture_output=True, text=True, timeout=10)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        results = json.loads(ran.stdout)
        for mode, row in results.items():
            with self.subTest(mode=mode):
                self.assertEqual(row['before'], row['after'])
                self.assertEqual(row['local'], ['model-status','chat-clear'] if mode == 'clear' else ['model-status'])
                self.assertEqual('Assignment and Google Calendar · possible overlaps' in row['text'],
                                 mode in ('overlap','partial','microseconds','touching'))
        self.assertIn('1 returned blocking event overlaps', results['overlap']['text'])
        self.assertIn('No blocking overlap appeared in the returned events', results['partial']['text'])
        self.assertIn('Partial coverage', results['partial']['text'])
        self.assertIn('calendar@example.test', results['overlap']['text'])
        self.assertIn('outside the reviewed Calendar window', results['outside']['text'])
        for mode in ('no-calendar','switch','stale'):
            self.assertIn('Review a Google Calendar window in this chat', results[mode]['text'])
        self.assertIn('1 returned blocking event overlaps', results['microseconds']['text'])
        self.assertIn('No blocking overlap appeared', results['touching']['text'])
