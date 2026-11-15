"""Saved assignment lifecycle through the real chat dispatch and a native bridge stub."""
import json
from pathlib import Path
import subprocess
import unittest

from tests.test_chat_start import _DRIVER


class CanvasSavedAssignmentsChatTests(unittest.TestCase):
    def test_exact_list_plan_withdraw_forget_and_retired_actions(self):
        path = Path(__file__).resolve().parents[1] / 'ui/app.js'
        driver = _DRIVER.split('(async()=>{')[0] + r"""
(async()=>{
 const outcomes={};
 for(const mode of ["plan","withdraw","forget","next","clear","mismatch","proposal","proposal-drift","invalid-list","absent","setup"]){
  const native=[];
  let setupListCount=0;
  const listing={profile:"canvas-saved-assignments-v1",origin:"https://school.example.test",
    items:[{ticket:"a".repeat(32),title:"Synthetic assignment",course_id:"82",assignment_id:"11",
      due_state:"value",due_at:"2030-12-03T14:30:00-00:00",planning_reviewed:mode==="withdraw" || mode.startsWith("proposal"),
      planning_summary:mode==="withdraw" || mode.startsWith("proposal")?{earliest:"2030-12-03T12:30:00Z",
      deadline:"2030-12-03T16:30:00Z",minutes:45,schedule_eligible:true}:null}],
    next_ticket:["next","setup"].includes(mode)?"b".repeat(32):null};
  const bridge=mode==="absent"?null:{messageHandlers:{canvasAssignment:{postMessage:q=>{
   native.push(q);
   if(q.canvas_action==="saved-assignments"){
    if(mode==="invalid-list")return {...listing,items:[listing.items[0],listing.items[0]]};
    if(mode==="setup" && ++setupListCount===2)return {...listing,origin:"https://replacement.example.test",
      items:[{...listing.items[0],ticket:"d".repeat(32),title:"Replacement account assignment"}],next_ticket:"e".repeat(32)};
    return listing;
   }
   if(q.saved_next_ticket)return {...listing,next_ticket:null,items:[]};
   if(q.cancel)return null;
   if(q.saved_action==="propose")return {profile:"canvas-saved-assignment-proposal-v1",ticket:q.saved_assignment_ticket,
     start:q.start,end:q.end,block:{start:"2030-12-03T12:30:00Z",end:mode==="proposal-drift"?
     "2030-12-04T13:00:00Z":"2030-12-03T13:00:00Z"},remaining_minutes:15};
   return {profile:"canvas-saved-assignment-change-v1",
     ticket:mode==="mismatch"?"c".repeat(32):q.saved_assignment_ticket,action:q.saved_action,
     schedule_eligible:q.saved_action==="plan"?true:null};
  }}}};
  const p=await boot(bridge,"canvas");
  const t=p.get("chat-transcript"), walk=n=>[n,...n.children.flatMap(walk)];
  const button=name=>walk(t).find(n=>n.listeners.click && n.textContent===name);
  p.get("chat-text").value="Show saved Canvas assignments";
  await p.run("sendChat({preventDefault(){}})");
  const before=native.slice();
  if(mode==="plan"){
   await button("Review for planning").listeners.click();
   const click=button("Review exact planning details");
   await click.listeners.click();await flush();
   const invalid=native.length;
   const fields=walk(t).filter(n=>["2030-12-03T12:30:00Z","2030-12-03T16:30:00Z","45"].includes(n.placeholder));
   fields[0].value="2030-12-03T12:30:00Z"; fields[1].value="2030-12-03T16:30:00Z"; fields[2].value="45";
   await click.listeners.click();await flush();
   if(native.length!==1)throw Error("dispatched without applicability or signup");
   walk(t).find(n=>n.children.some(child=>child.value==="applicable")).value="applicable";
   walk(t).find(n=>n.children.some(child=>child.value==="not-required")).value="not-required";
   await click.listeners.click();await flush();await click.listeners.click();await flush();
   outcomes[mode]={invalid};
  }else if(mode.startsWith("proposal")){
   await button("Propose work in a window").listeners.click();
   const fields=walk(t).filter(n=>["2030-12-03T12:00:00Z","2030-12-03T17:00:00Z"].includes(n.placeholder));
   fields[0].value="2030-12-03T12:00:00Z";fields[1].value="2030-12-03T13:00:00Z";
   await button("Propose assignment work").listeners.click();await flush();
  }else if(mode==="setup"){
   await button("Review for planning").listeners.click();
   const review=button("Review exact planning details");
   const forget=button("Review forgetting assignment");
   const next=button("Show older saved assignments");
   await p.get("open-account-setup").listeners.click();
   await p.get("skip-account-setup").listeners.click();
   const retired=[review,forget,next].every(control=>control.disabled);
   await review.listeners.click();await forget.listeners.click();await next.listeners.click();
   await flush();
   const afterStale=native.slice();
   p.get("chat-text").value="Show saved Canvas assignments";
   await p.run("sendChat({preventDefault(){}})");
   const fresh=walk(t).findLast(n=>n.listeners.click&&n.textContent==="Show older saved assignments");
   outcomes[mode]={retired,afterStale,fresh:Boolean(fresh&&!fresh.disabled),
     replacement:t.textContent.includes("Replacement account assignment")};
  }else if(mode==="next"){
   await button("Show older saved assignments").listeners.click();
  }else if(["withdraw","forget","clear","mismatch"].includes(mode)){
   const action=button(mode==="withdraw"?"Review removing planning input":"Review forgetting assignment");
   if(mode==="clear")await p.run("clearChat()");
   await action.listeners.click();await flush();await action.listeners.click();await flush();
  }
  outcomes[mode]={...outcomes[mode],before,native,rendered:t.textContent,local:p.calls.map(c=>c.cmd)};
 }
 process.stdout.write(JSON.stringify(outcomes));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
"""
        ran = subprocess.run(['node', '-e', driver, str(path)], capture_output=True, text=True, timeout=10)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        results = json.loads(ran.stdout)
        for mode, row in results.items():
            with self.subTest(mode=mode):
                expected = [] if mode == 'absent' else [dict(canvas_action='saved-assignments')]
                self.assertEqual(row['before'], expected)
                if mode in ('forget', 'withdraw', 'mismatch', 'plan'):
                    fields = dict(saved_assignment_ticket='a'*32, saved_action='forget' if mode == 'mismatch' else mode)
                    if mode == 'plan':
                        self.assertEqual(row['invalid'], 1)
                        fields.update(earliest='2030-12-03T12:30:00Z', deadline='2030-12-03T16:30:00Z', minutes=45,
                                      applicability='applicable', signup='not-required')
                    expected.append(fields)
                elif mode.startswith('proposal'):
                    expected.append(dict(saved_assignment_ticket='a'*32, saved_action='propose',
                                         start='2030-12-03T12:00:00Z', end='2030-12-03T13:00:00Z'))
                elif mode == 'next':
                    expected.append(dict(saved_next_ticket='b'*32))
                elif mode == 'setup':
                    self.assertTrue(row['retired'])
                    self.assertEqual(row['afterStale'], expected)
                    self.assertTrue(row['fresh'])
                    self.assertTrue(row['replacement'])
                    expected = expected + [dict(canvas_action='saved-assignments')]
                elif mode == 'clear':
                    expected.append(dict(cancel=True))
                self.assertEqual(row['native'], expected)
                self.assertEqual(row['local'], ['model-status','chat-clear'] if mode == 'clear' else ['model-status'])
        self.assertIn('Saved your confirmed planning input', results['plan']['rendered'])
        self.assertIn('The saved assignment remains', results['withdraw']['rendered'])
        self.assertIn('excluded from future retrieval', results['forget']['rendered'])
        self.assertNotIn('excluded from future retrieval', results['mismatch']['rendered'])
        self.assertNotIn('Synthetic assignment', results['invalid-list']['rendered'])
        self.assertNotIn('Synthetic assignment', results['clear']['rendered'])
        self.assertIn('15 minutes remain unplaced', results['proposal']['rendered'])
        self.assertIn('Does not check your calendar', results['proposal']['rendered'])
        self.assertNotIn('Possible work from', results['proposal-drift']['rendered'])
        self.assertIn('Your planning review: 45 minutes', results['withdraw']['rendered'])

    def test_canvas_generation_change_retires_saved_controls_and_late_list(self):
        path = Path(__file__).resolve().parents[1] / "ui/app.js"
        driver = _DRIVER.split("(async()=>{")[0].replace(
            "window:{addEventListener(){},dispatchEvent(){}}",
            "window:{events:new Map(),addEventListener(k,f){this.events.set(k,f);},dispatchEvent(e){this.events.get(e.type)?.(e);}}",
        ) + r"""
(async()=>{
 const rows=[];
 for(const mode of ["initial","visible","pending","pending-action"]){
   const native=[], ready=deferred(), late=deferred();
   let reads=0;
   const actionStarted=deferred(),actionResult=deferred();
   const list=fresh=>({profile:"canvas-saved-assignments-v1",origin:fresh?"https://new.example.test":"https://prior.example.test",
     items:[{ticket:(fresh?"c":"a").repeat(32),title:fresh?"Current assignment":"Prior assignment",course_id:"82",
       assignment_id:"11",due_state:"value",due_at:"2030-12-03T14:30:00Z",planning_reviewed:false,planning_summary:null}],
     next_ticket:(fresh?"d":"b").repeat(32)});
   const p=await boot({messageHandlers:{canvasAssignment:{postMessage(q){
     native.push(q);
     if(q.saved_action==="forget"){actionStarted.resolve();return actionResult.promise;}
     if(!q.canvas_action)return null;
     reads++;
     if(reads===1&&["initial","pending"].includes(mode)){ready.resolve();return late.promise;}
     return list(reads>1);
   }}}},"canvas");
   const t=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
   const control=name=>walk(t).findLast(n=>n.textContent===name&&n.listeners.click);
   const show=()=>{p.get("chat-text").value="Show saved Canvas assignments";return p.run("sendChat({preventDefault(){}})");};
   const first=show();
   if(["initial","pending"].includes(mode)){
     await ready.promise;
     p.run("window.dispatchEvent({type:'imperium-canvas-connection-changed',detail:{initial:"+(mode==="initial")+"}})");
     late.resolve(list(false));
   }
   await first;
   const previous=control("Show older saved assignments");
   if(mode==="visible"){
     p.run("window.dispatchEvent({type:'imperium-canvas-connection-changed',detail:{initial:false}})");
     await previous.listeners.click();
   }
   if(mode==="pending-action"){
     const dispatched=control("Review forgetting assignment").listeners.click();
     await actionStarted.promise;
     p.run("window.dispatchEvent({type:'imperium-canvas-connection-changed',detail:{initial:false}})");
     actionResult.resolve({profile:"canvas-saved-assignment-change-v1",ticket:"a".repeat(32),action:"forget",schedule_eligible:null});
     await dispatched;
     await flush();
   }
   const seen=t.textContent.includes("Prior assignment");
   const disabled=Boolean(previous?.disabled);
   if(mode!=="initial")await show();
   rows.push({mode,seen,disabled,reads,native,fresh:t.textContent.includes("Current assignment"),lateSuccess:t.textContent.includes("excluded from future retrieval"),busy:p.run("chatBusy")});
 }
 process.stdout.write(JSON.stringify(rows));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
"""
        result = subprocess.run(["node", "-e", driver, str(path)], capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        for row in json.loads(result.stdout):
            with self.subTest(mode=row["mode"]):
                self.assertEqual(row["seen"], row["mode"] != "pending")
                self.assertEqual(row["disabled"], row["mode"] in ("visible", "pending-action"))
                self.assertEqual(row["fresh"], row["mode"] != "initial")
                first = {"canvas_action": "saved-assignments"}
                expected = [first] * row["reads"]
                if row["mode"] == "pending-action":
                    expected.insert(1, {"saved_assignment_ticket": "a" * 32, "saved_action": "forget"})
                self.assertEqual(row["native"], expected)
                self.assertFalse(row["lateSuccess"])
                self.assertFalse(row["busy"])
