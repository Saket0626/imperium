"""Synthetic real HTTP and private controller checks for saved-window reuse."""
import json
from datetime import datetime, timezone

import subprocess
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from imperium.native_web import CanvasControlFault
from imperium.web import create_server
from tests import test_canvas_main_day as base
from tests import test_web_chat as http_fixture
from tests.test_chat_start import _DRIVER

START = '2030-12-03T12:30:00Z'
END = '2030-12-03T16:00:00Z'
WINDOW = dict(start=START,end=END)


class SavedCanvasWindowTests(unittest.TestCase):
    post = http_fixture.ChatHTTPTests.post

    def setUp(self):
        fixture = base.CanvasMainDayTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.fixture=fixture
        self.predictor=http_fixture.Predictor()
        with patch("imperium.web.LocalRuntime",return_value=self.predictor):
            self.server=create_server(str(fixture.fixture.broker.root),0)
        self.addCleanup(self.server.server_close)
        self.server.canvas_auth=fixture.fixture.service._auth
        self.server.agent.clock=fixture.agent.clock
        fixture.fixture.service._planning_agent=self.server.agent
        worker=threading.Thread(target=self.server.serve_forever,daemon=True)
        worker.start()
        self.addCleanup(worker.join,3)
        self.addCleanup(self.server.shutdown)
        response=self.post(dict(cmd='local-memory-save',kind='preference',text='Private synthetic planning note'))[1]
        note,=response['records']
        self.note=note
        self.saved_fields=dict(note_id=note['id'],store_epoch=response['store_epoch'],kind=note['kind'],text=note['text'],
                               selection_proof=note['selection_proof'],**WINDOW)
        self.row,=self.post(dict(cmd='planning-preference-save',**self.saved_fields))[1]['records']

    def stage(self,row=None):
        code,body=self.post(dict(cmd='canvas-work-window-review',**(row or self.row)))
        self.assertEqual(code,200)
        return body

    def claim(self,ticket,window=None,**fields):
        return self.fixture.day(window_ticket=ticket,work_exclusion=window or WINDOW,**fields)['day_plan']

    def test_exact_review_is_single_use_and_does_not_change_state(self):
        broker=self.fixture.fixture.broker
        before=broker.task_path.read_bytes(),broker.provider_path.read_bytes()
        self.assertEqual(self.fixture.day()['day_plan']['remaining_minutes'],0)
        self.assertEqual(self.stage(dict(self.row,selection_proof='0'*64))['status'],'rejected')
        self.assertEqual(self.post(dict(cmd='canvas-work-window-review',**self.row,canvas_account='42'))[0],400)
        ready=self.stage()
        with self.assertRaises(CanvasControlFault):
            self.fixture.day(window_ticket=ready['ticket'])

        self.assertEqual(set(ready),{'status','ticket','work_exclusion'})
        self.assertRegex(ready['ticket'],r'\A[a-f0-9]{32}\Z')
        self.assertEqual(ready['work_exclusion'],WINDOW)
        plan=self.claim(ready['ticket'])
        self.assertEqual(plan['work_exclusion'],WINDOW)
        self.assertEqual(plan['remaining_minutes'],90)
        self.assertEqual([b['kind'] for b in plan['blocks']],['fixed'])
        for canary in (self.note['text'],self.row['id'],self.row['store_epoch'],ready['ticket']):
            self.assertNotIn(canary,repr(plan))
        with self.assertRaises(CanvasControlFault):self.claim(ready['ticket'])
        self.assertEqual(before,(broker.task_path.read_bytes(),broker.provider_path.read_bytes()))
        self.assertEqual((len(self.fixture.fixture.reads),self.predictor.requests), (4,[]))

    def test_clear_changed_window_and_expired_host_window_refuse(self):
        original=self.stage()
        with self.assertRaises(CanvasControlFault):self.claim(original['ticket'],dict(WINDOW,end='2030-12-03T15:00:00Z'))
        with self.assertRaises(CanvasControlFault):self.claim(original['ticket'])
        original=self.stage()
        self.post({'cmd':'chat-clear'})
        with self.assertRaises(CanvasControlFault):self.claim(original['ticket'])
        original=self.stage()
        self.server.agent.clock=lambda:datetime(2030,12,3,12,31,tzinfo=timezone.utc)
        with self.assertRaises(CanvasControlFault):self.claim(original['ticket'])
        self.assertEqual(self.stage()['status'],'rejected')

    def test_new_stage_retires_the_old_ticket_and_timeout_has_no_effect(self):
        old=self.stage()
        ready=self.stage()
        with self.assertRaises(CanvasControlFault):self.claim(old['ticket'])
        self.assertEqual(self.claim(ready['ticket'])['work_exclusion'],WINDOW)
        ready=self.stage()
        agent=self.server.agent
        with agent._lock:
            held=agent._canvas_work_window
            agent._canvas_work_window=held[:2]+(0,)+held[3:]
        with self.assertRaises(CanvasControlFault):self.claim(ready['ticket'])
        self.assertEqual(self.fixture.day()['day_plan']['remaining_minutes'],0)

    def test_new_review_remains_claimable_when_an_older_review_finishes_after_it(self):
        from imperium.planning_preferences import PlanningPreferences

        entered, release = threading.Event(), threading.Event()
        original = PlanningPreferences.review_exclusion
        responses = []

        def hold_first(preferences, fields):
            validate = original(preferences, fields)
            if entered.is_set():
                return validate

            def held():
                entered.set()
                if not release.wait(5):
                    raise TimeoutError()
                return validate()

            return held

        with patch.object(PlanningPreferences, 'review_exclusion', hold_first):
            thread = threading.Thread(target=lambda: responses.append(self.stage()))
            thread.start()
            try:
                self.assertTrue(entered.wait(3))
                latest = self.stage()
            finally:
                release.set()
                thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(responses[0]['status'], 'rejected')
        self.assertEqual(self.claim(latest['ticket'])['work_exclusion'], WINDOW)

    def test_withdrawal_during_allocation_discards_the_proposal(self):
        from imperium.day_plan import propose_day_with_exclusion
        original=self.stage()
        observed=[]
        def allocate(*args,**kwargs):
            plan=propose_day_with_exclusion(*args,**kwargs)
            if not observed:
                observed.append(self.post(dict(cmd='planning-preference-revoke',**self.row))[1]['local_change'])
            return plan
        with patch('imperium.day_plan.propose_day_with_exclusion',allocate),self.assertRaises(CanvasControlFault):
            self.claim(original['ticket'])
        self.assertEqual(observed,['retrieval-excluded'])
        self.assertEqual(self.stage()['status'],'rejected')
        self.assertEqual(self.fixture.day()['day_plan']['remaining_minutes'],0)

    def test_independent_local_profile_refuses_another_profiles_proof_and_ticket(self):
        other=SavedCanvasWindowTests()
        other.setUp()
        self.addCleanup(other.doCleanups)
        self.assertEqual(self.fixture.account['user_id'],other.fixture.account['user_id'])
        self.assertNotEqual(self.row['store_epoch'],other.row['store_epoch'])
        self.assertEqual(other.stage(self.row)['status'],'rejected')
        ready=self.stage()
        with self.assertRaises(CanvasControlFault):other.claim(ready['ticket'])
        self.assertEqual(other.claim(other.stage()['ticket'])['work_exclusion'],WINDOW)
        self.assertEqual(self.claim(ready['ticket'])['work_exclusion'],WINDOW)

    def test_same_identity_reconnect_does_not_reuse_the_previous_stage(self):
        from urllib.parse import parse_qs,urlsplit,urlencode
        original=self.stage()
        auth=self.server.canvas_auth
        status=auth.disconnect(expected_generation=self.fixture.account['generation'])
        self.assertEqual(self.stage()['status'],'rejected')
        begun=auth.begin(expected_generation=status['generation'],human_confirmed=True)
        token=parse_qs(urlsplit(begun['authorization_url']).query)['state'][0]
        status=auth.complete(self.fixture.fixture.publisher.callback+'?'+urlencode(dict(state=token,code='synthetic')))
        connection={k:status[k] for k in ('user_id','connection_id','generation')}
        with self.assertRaises(CanvasControlFault):self.claim(original['ticket'],**connection)
        self.assertEqual(self.claim(self.stage()['ticket'],**connection)['work_exclusion'],WINDOW)


class SavedCanvasWindowChatTests(unittest.TestCase):
    def test_only_the_explicit_review_can_stage_a_window(self):
        script=_DRIVER.split('(async()=>{')[0]+r"""
(async()=>{
 const out={};
 const start="2030-12-03T12:30:00Z",end="2030-12-03T16:00:00Z",window={start,end};
 const id="00000000-0000-4000-8000-000000000001";
 const note={id,note_id:id,store_epoch:id,kind:"preference",text:"PRIVATE_NOTE",start,end,selection_proof:"a".repeat(64)};
 for(const mode of ["approve","decline","changed","retired","setup-during-review","setup-before-review","setup-during-list"]){
  const requests=[],held=deferred();
  const page=await boot({messageHandlers:{canvasAssignment:{postMessage:q=>{
    requests.push(q);
    if(q.canvas_action)return {profile:"canvas-saved-assignments-v1",origin:"https://school.example.test",next_ticket:null,
      items:[{ticket:"b".repeat(32),title:"Assignment",course_id:"1",assignment_id:"2",due_state:"null",due_at:null,planning_reviewed:true,
       planning_summary:{earliest:start,deadline:end,minutes:45,schedule_eligible:true}}]};
    if(mode==="decline"||q.cancel)return null;
    return {profile:"canvas-saved-assignment-day-v1",ticket:q.saved_assignment_ticket,
      plan:{start:"2030-12-03T12:00:00Z",end:"2030-12-04T12:00:00Z",omitted_blocks:0,
        assignment_minutes:45,remaining_minutes:45,assignment_room:0,needs_review:true,omitted_notices:0,
        unavailable_inputs:0,other_notice_counts:{},blocks:[],work_exclusion:window,
        notices:[{title:"Assignment",reason:"capacity",minutes:45,selected_canvas:true}]}};
  }}}},"canvas");
  page.handlers["planning-preference-list"]=()=>({status:"planning-preference-list",profile:"explicit-absolute-work-preferences-launch-v2",
    store_epoch:id,records:[note],scope:"absolute-UTC-window; explicit selection required for every proposal",
    authority:"caller-entered-preference-only",model_use:false,automatic_use:false,effects:[],local_change:"none",
    target_id:null,retention:"At most 64 retained preferences including revoked and old-epoch rows. Revocation excludes retrieval; it does not purge bytes or reclaim capacity."});
  const ready={status:"canvas-work-window-ready",ticket:"c".repeat(32),
    work_exclusion:mode==="changed"?{start,end:"2030-12-03T15:00:00Z"}:window};
  page.handlers["canvas-work-window-review"]=()=>["retired","setup-during-review"].includes(mode)?held.promise:ready;
  const transcript=page.get("chat-transcript");
  const walk=n=>[n,...n.children.flatMap(walk)];
  const find=label=>walk(transcript).find(n=>n.listeners.click && n.textContent===label);
  page.get("chat-text").value="Show saved Canvas assignments";
  await page.run("sendChat({preventDefault(){}})");
  const initial=page.calls.map(q=>q.cmd);
  const visit=async()=>{
   await page.get("open-account-setup").listeners.click();
   await page.get("skip-account-setup").listeners.click();
  };
  if(mode==="setup-during-list"){
   const list=page.handlers["planning-preference-list"]();
   page.handlers["planning-preference-list"]=()=>held.promise;
   const pendingList=find("Review a saved time to keep free").listeners.click();
   await flush();await visit();held.resolve(list);await pendingList;
   out[mode]={initial,requests,calls:page.calls.map(q=>q.cmd),text:transcript.textContent,
      visible:!!find("Review "+start+" to "+end)};
   continue;
  }
  await find("Review a saved time to keep free").listeners.click();
  if(mode==="setup-before-review")await visit();
  const selected=find("Review "+start+" to "+end);
  await selected.listeners.click();await flush();
  if(mode==="setup-during-review"){await visit();held.resolve(ready);await flush();}
  if(mode==="retired"){await page.run("clearChat()");held.resolve(ready);await flush();}
  await selected.listeners.click();await flush();
  out[mode]={initial,requests,calls:page.calls.map(q=>q.cmd),text:transcript.textContent};
 }
 process.stdout.write(JSON.stringify(out));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
"""
        path=Path(__file__).resolve().parents[1]/'ui/app.js'
        ran=subprocess.run(['node','-e',script,str(path)],capture_output=True,text=True,timeout=8)
        self.assertEqual(ran.returncode,0,ran.stderr)
        for mode,row in json.loads(ran.stdout).items():
            with self.subTest(mode=mode):
                self.assertEqual(row['initial'],['model-status'])
                commands=['model-status','planning-preference-list']
                if mode not in ('setup-before-review','setup-during-list'):
                    commands.append('canvas-work-window-review')
                if mode=='retired':commands.append('chat-clear')
                self.assertEqual(row['calls'],commands)
                if mode=='setup-during-list':
                    self.assertFalse(row['visible'])
                requests=[dict(canvas_action='saved-assignments')]
                if mode in ('approve','decline'):
                    requests.append(dict(saved_assignment_ticket='b'*32,saved_action='day',work_exclusion=WINDOW,window_ticket='c'*32))
                if mode=='retired':requests.append(dict(cancel=True))
                self.assertEqual(row['requests'],requests)
                self.assertEqual('Your saved window was used for this proposal only.' in row['text'],mode=='approve')
                self.assertNotIn('PRIVATE_NOTE',row['text'])
