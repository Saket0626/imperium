"""One explicit UTC flexible-work exclusion, linked to a current note, no AI."""
from datetime import datetime,timedelta,timezone
from pathlib import Path
import copy,json,subprocess,tempfile,unittest,uuid
from unittest.mock import Mock
from imperium.broker import Broker,database
from imperium.agent_session import AgentSession
from imperium.day_plan import DayPlanError,parse_work_exclusion,propose_day,propose_day_with_exclusion
from imperium.local_user_memory import LocalUserMemory,WINDOW_DISCLOSURE
from imperium.reviewed_obligations import ReviewedObligations
from imperium.runtime import RuntimeFault
from tests import test_web_chat as helpers
from tests.test_local_memory_plan_peer import HUMAN
UTC=timezone.utc
T=lambda hour,minute=0:datetime(2030,12,3,hour,minute,tzinfo=UTC)
W={'start':'2030-12-03T10:00:00Z','end':'2030-12-03T11:00:00Z'}

class AllocatorTests(unittest.TestCase):
    def test_split_edges_fixed_event_preserved_without_new_event_or_conflict(self):
        hard=[dict(id='fixed',title='Real admitted event',start=T(10,15),end=T(10,45))]
        work=[dict(id='work',title='Admitted120',minutes=120,earliest=T(9),deadline=T(12),priority=3,state='open')]
        out=propose_day_with_exclusion(T(9),T(12),hard,work,W)
        self.assertEqual([(b['start'],b['end']) for b in out['blocks'] if b['kind']=='work'],[('2030-12-03T09:00:00Z','2030-12-03T10:00:00Z'),('2030-12-03T11:00:00Z','2030-12-03T12:00:00Z')])
        self.assertEqual([b for b in out['blocks'] if b['kind']=='fixed'],[dict(id='fixed',title='Real admitted event',start='2030-12-03T10:15:00Z',end='2030-12-03T10:45:00Z',kind='fixed')])
        self.assertEqual(out['hard_conflicts'],[]);self.assertEqual(out['unmet'],[]);self.assertEqual(out['work_exclusion'],W)
        self.assertEqual(work[0]['minutes'],120);self.assertEqual(work[0]['priority'],3)
    def test_only_capacity_removed_reports_unmet_not_false_placement(self):
        work=[dict(id='work',title='One hour',minutes=60,earliest=T(10),deadline=T(11),priority=0,state='open')]
        out=propose_day_with_exclusion(T(9),T(12),[],work,W)
        self.assertEqual(out['blocks'],[]);self.assertEqual(out['unmet'],[dict(id='work',remaining_minutes=60,reason='capacity')]);self.assertFalse(out['all_placed'])
    def test_parser_and_exact_horizon_do_not_clamp_or_interpret_local_time(self):
        for start,end in [('2030-02-30T10:00:00Z',W['end']),('2030-12-03T24:00:00Z',W['end']),('2030-12-03T10:00:01Z',W['end']),('２０３０-12-03T10:00:00Z',W['end']),('2030-12-03T10:00:00+00:00',W['end']),('',W['end']),(W['end'],W['start'])]:
            with self.subTest(start=start):
                with self.assertRaises(DayPlanError):parse_work_exclusion(dict(start=start,end=end))
        self.assertEqual(parse_work_exclusion(W,T(10),T(11)),(T(10),T(11)))
        with self.assertRaises(DayPlanError):parse_work_exclusion(W,T(10)+timedelta(seconds=1),T(12))
        with self.assertRaises(DayPlanError):parse_work_exclusion(W,T(9),T(10,59))
        with self.assertRaises(DayPlanError):parse_work_exclusion(dict(W,extra=True))
    def test_old_allocator_byte_equal_to_pinned_prechange_source(self):
        # Immutable accepted commit, not moving HEAD or a copy of the new implementation.
        code=subprocess.check_output(['git','show','80b3b9f:prototype/imperium/day_plan.py'],text=True)
        scope={};exec(compile(code,'accepted-80b3b9f-day-plan','exec'),scope)
        work=[dict(id='w',title='Work',minutes=90,earliest=T(9),deadline=T(12),priority=0,state='open')]
        self.assertEqual(propose_day(T(9),T(12),[],work),scope['propose_day'](T(9),T(12),[],work))

class AppliedTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.b=Broker(self.tmp.name)
        self.m=LocalUserMemory(self.b);self.saved=self.m.save('preference','Synthetic NOTE_CANARY prefers 02:00, but no time is inferred.')
        self.r=self.saved['records'][0];self.runtime=helpers.Predictor();self.a=AgentSession(self.b,self.runtime,clock=lambda:T(9))
        self.b.grant('course','source-fixture');quote='Synthetic work due December3; no registration confirmation.'
        self.b.register_source('fixture:exclude',quote.encode(),'v1','course');s=self.b.source_snapshot('fixture:exclude')
        citation=dict(source_id=s.source_id,revision=s.revision,sha256=s.sha256,grant_generation=s.generation,start=0,end=len(s.content),offset_basis='utf8-bytes')
        h=dict(HUMAN,title='Synthetic reviewed work',earliest='2030-12-03T09:00:00Z',deadline='2030-12-03T12:00:00Z',minutes=120)
        self.store=ReviewedObligations(self.b);self.review_id=str(uuid.uuid4());self.store.admit(self.review_id,citation,quote,h)
    def run_plan(self,planner=None,current=None,**fields):
        args=dict(identifier=self.r['id'],store_epoch=self.saved['store_epoch'],kind=self.r['kind'],text=self.r['text'],start=W['start'],end=W['end'],planner=planner or self.a.reviewed_plan,current=current or self.a.planning_guard());args.update(fields)
        return self.m.window_plan(**args)
    def test_real_plan_changes_work_only_explicit_window_and_never_persists(self):
        before=self.a.reviewed_plan();spy=Mock(wraps=self.a.reviewed_plan);out=self.run_plan(spy)
        spy.assert_called_once_with(W);self.assertEqual(out['status'],'local-memory-window-plan');self.assertEqual(out['work_exclusion'],W);self.assertEqual(out['disclosure'],WINDOW_DISCLOSURE)
        self.assertFalse(out['allocation_uses_statement']);self.assertTrue(out['allocation_uses_explicit_window']);self.assertFalse(out['persisted'])
        blocks=out['plan']['data']['proposal']['blocks'];self.assertEqual(len(blocks),2);self.assertNotIn('NOTE_CANARY',json.dumps(out['plan']))
        self.assertEqual(self.a.reviewed_plan(),before);self.assertEqual(self.runtime.requests,[]);self.assertEqual(self.runtime.starts,0);self.assertEqual(self.a._history,[]);self.assertEqual(self.b.effects(),[])
        self.assertEqual(self.m.read()['records'],[self.r])
    def test_forget_revoke_after_planner_and_clear_after_planner_refuse(self):
        for action in ['clear','revoke']:
            with self.subTest(action=action):
                def callback(window):
                    result=self.a.reviewed_plan(window)
                    if action=='clear':self.a.clear()
                    elif action=='revoke':self.b.revoke('course')
                    else:self.m.forget(self.r['id'],self.saved['store_epoch'],self.r['kind'],self.r['text'])
                    return result
                with self.assertRaises(RuntimeFault):self.run_plan(callback)
    def test_forget_during_applied_plan_refuses(self):
        def callback(window):
            result=self.a.reviewed_plan(window)
            self.m.forget(self.r['id'],self.saved['store_epoch'],self.r['kind'],self.r['text'])
            return result
        with self.assertRaises(RuntimeFault):self.run_plan(callback)
    def test_hostile_ignored_window_or_overlap_refuses_before_publication(self):
        ignored=self.a.reviewed_plan()
        with self.assertRaises(RuntimeFault):self.run_plan(lambda window:ignored)
        good=self.a.reviewed_plan(W)
        bad=copy.deepcopy(good);bad['data']['proposal']['blocks'][0]['end']='2030-12-03T10:01:00Z'
        with self.assertRaises(RuntimeFault):self.run_plan(lambda window:bad)
    def test_actual_clock_and_empty_reviewed_store_refuse_not_echo_application(self):
        self.a.clock=lambda:T(10)+timedelta(seconds=1)
        with self.assertRaises(RuntimeFault):self.run_plan()
        self.a.clock=lambda:T(9);self.store.forget(self.review_id)
        with self.assertRaises(RuntimeFault):self.run_plan()

class WindowHTTPTests(unittest.TestCase):
    setUp=helpers.ChatHTTPTests.setUp
    tearDown=helpers.ChatHTTPTests.tearDown
    post=helpers.ChatHTTPTests.post
    def test_closed_route_no_reviewed_rows_refuses_without_ai_or_note_mutation(self):
        s=self.post(dict(cmd='local-memory-save',kind='goal',text='Synthetic HTTP note'))[1];r=s['records'][0]
        fields=dict(cmd='local-memory-window-plan',selection_proof=r['selection_proof'],id=r['id'],store_epoch=s['store_epoch'],kind=r['kind'],text=r['text'],**W)
        self.assertEqual(self.post(dict(fields,extra=True))[0],400)
        self.assertEqual(self.post(fields)[1]['status'],'rejected')
        self.assertEqual(self.post(dict(cmd='local-memory-list'))[1]['records'],[r]);self.assertEqual(self.predictor.requests,[]);self.assertEqual(self.predictor.starts,0)

from tests.test_local_user_memory import SCRIPT as MEMORY_SCRIPT
SCRIPT=MEMORY_SCRIPT.split('(async()=>{')[0].replace('createElement(){return new El();}','createElement(tag){const e=new El();e.tag=tag;return e;}')+r'''
const win={start:'2030-12-03T10:00:00Z',end:'2030-12-03T11:00:00Z'};
const btn=(p,t)=>walk(p.get('chat-transcript')).find(x=>x.textContent===t&&typeof x.listeners.click==='function');
const inputs=p=>walk(p.get('chat-transcript')).filter(x=>x.tag==='input');
const result=p=>({status:'local-memory-window-plan',profile:'selected-work-exclusion-launch-v2',statement:packet('local-memory-selected',[row()],'none',id),plan:{status:'answered',reply:'APPLIED_WINDOW_CANARY',tool:'day.reviewed',data:{work_exclusion:{...win},proposal:{work_exclusion:{...win},blocks:[{id:'w',title:'Work',start:'2030-12-03T09:00:00Z',end:win.start,kind:'work'},{id:'f',title:'Fixed',start:'2030-12-03T10:15:00Z',end:'2030-12-03T10:45:00Z',kind:'fixed'}]}},authority:'read-only-tools',effects:[],history_scope:'explicit host plan; no model or history mutation'},model_use:false,allocation_uses_statement:false,allocation_uses_explicit_window:true,selection_scope:'this-response-only',effects:[],schedule_eligible:false,disclosure:p.run('localWindowDisclosure'),work_exclusion:{...win},persisted:false});
async function ready(){const p=await page();await send(p,'show local memory');p.handlers['local-memory-window-plan']=()=>result(p);return p;}
function review(p){btn(p,'Review one-time work exclusion').listeners.click();return inputs(p);}
function fill(p){const a=inputs(p);a[0].value=win.start;a[1].value=win.end;}
(async()=>{
 const out={};
 {const p=await ready(),before=p.calls.length,a=review(p);out.empty=a.map(x=>x.value);out.reviewCalls=p.calls.length-before;fill(p);const b=btn(p,'Apply window for this proposal');await b.listeners.click();await b.listeners.click();out.valid={text:p.get('chat-transcript').textContent,calls:p.calls.map(x=>x.cmd),payload:p.calls.find(x=>x.cmd==='local-memory-window-plan'),busy:p.run('chatBusy'),disabled:b.disabled};}
 {const p=await ready();review(p);fill(p);btn(p,'Cancel work exclusion').listeners.click();await btn(p,'Apply window for this proposal').listeners.click();out.cancel=p.calls.filter(x=>x.cmd==='local-memory-window-plan').length;}
 out.bad=[];
 for(const poison of [v=>({...v,plan:{...v.plan,data:{...v.plan.data,proposal:{...v.plan.data.proposal,blocks:[{id:'w',title:'PRIVATE_CANARY',start:0,end:1,kind:'work'}]}}}}),v=>({...v,persisted:true}),v=>({...v,profile:'selected-local-plan-launch-v2'}),v=>({...v,work_exclusion:{...win,end:win.start}}),v=>({...v,plan:{...v.plan,data:{...v.plan.data,proposal:{blocks:[]}}}}),v=>({...v,plan:{...v.plan,data:{...v.plan.data,proposal:{...v.plan.data.proposal,blocks:[{id:'w',title:'PRIVATE_CANARY',start:win.start,end:win.end,kind:'work'}]}}}}),v=>({...v,statement:{...v.statement,records:[row('PRIVATE_CANARY')]}}),v=>({...v,extra:true})]){const p=await ready();review(p);fill(p);p.handlers['local-memory-window-plan']=()=>poison(result(p));await btn(p,'Apply window for this proposal').listeners.click();out.bad.push(p.get('chat-transcript').textContent);}
 out.stale=[];
 for(const action of [p=>p.run('clearChat()'),p=>p.run('stopModel()'),p=>send(p,'show local memory'),p=>p.run('selectAttachment({id:"00000000-0000-4000-8000-000000000004",filename:"synthetic.txt",kind:"text",eligible:true})')]){const p=await ready();review(p);fill(p);const b=btn(p,'Apply window for this proposal');await action(p);await b.listeners.click();out.stale.push(p.calls.filter(x=>x.cmd==='local-memory-window-plan').length);}
 {const p=await ready();review(p);const d=deferred();fill(p);p.handlers['local-memory-window-plan']=()=>d.promise;const pending=btn(p,'Apply window for this proposal').listeners.click();await flush();await p.run('clearChat()');const n=deferred();p.handlers['local-memory-list']=()=>n.promise;const newer=send(p,'show local memory');await flush();d.resolve(result(p));await pending;out.late={text:p.get('chat-transcript').textContent,busy:p.run('chatBusy')};n.resolve(packet('local-memory-list',[row()]));await newer;out.finalBusy=p.run('chatBusy');}
 {const p=await ready();review(p);inputs(p)[0].value='from my note';inputs(p)[1].value=win.end;await btn(p,'Apply window for this proposal').listeners.click();out.invalid=p.calls.filter(x=>x.cmd==='local-memory-window-plan'||x.cmd==='agent-chat').length;}
 process.stdout.write(JSON.stringify(out));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
'''
class WindowDOMTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        r=subprocess.run(['node','-e',SCRIPT,str(Path(__file__).resolve().parents[1]/'ui/app.js')],capture_output=True,text=True,timeout=20)
        if r.returncode or not r.stdout:raise AssertionError(r.stderr)
        cls.v=json.loads(r.stdout)
    def test_explicit_blank_review_then_exact_one_shot_apply_no_ai(self):
        v=self.v;self.assertEqual(v['empty'],['','']);self.assertEqual(v['reviewCalls'],0)
        self.assertEqual(v['valid']['payload'],dict(selection_proof='f'*64,cmd='local-memory-window-plan',id='00000000-0000-4000-8000-000000000001',store_epoch='00000000-0000-4000-8000-000000000002',kind='preference',text=' Synthetic cafe\u0301 ',**W))
        self.assertEqual(v['valid']['calls'],['model-status','local-memory-list','local-memory-window-plan']);self.assertIn('APPLIED_WINDOW_CANARY',v['valid']['text']);self.assertIn(WINDOW_DISCLOSURE,v['valid']['text']);self.assertFalse(v['valid']['busy']);self.assertTrue(v['valid']['disabled'])
    def test_cancel_stale_bad_late_and_invalid_never_apply_or_fall_back(self):
        self.assertEqual(self.v['cancel'],0);self.assertEqual(self.v['invalid'],0);self.assertEqual(self.v['stale'],[0]*4)
        for text in self.v['bad']:self.assertNotIn('APPLIED_WINDOW_CANARY',text);self.assertNotIn('PRIVATE_CANARY',text)
        self.assertNotIn('APPLIED_WINDOW_CANARY',self.v['late']['text']);self.assertTrue(self.v['late']['busy']);self.assertFalse(self.v['finalBusy'])
