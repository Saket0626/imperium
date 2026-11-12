"""Selected caller context beside a real reviewed plan; disposable stores only."""
from contextlib import closing
import copy,json,shutil,sqlite3,tempfile,unittest,uuid
from pathlib import Path
from unittest.mock import Mock,patch
from imperium.broker import Broker,database
from imperium.local_user_memory import LocalUserMemory,PLAN_DISCLOSURE
from imperium.agent_session import AgentSession
from imperium.runtime import RuntimeFault
from tests import test_web_chat as helpers

class PlanTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.b=Broker(self.temp.name);self.m=LocalUserMemory(self.b)
        self.saved=self.m.save('goal','  Synthetic PLAN_CANARY cafe\u0301\ufeff ')
        self.row=self.saved['records'][0];self.runtime=helpers.Predictor();self.agent=AgentSession(self.b,self.runtime)
    def plan(self,planner=None,**change):
        fields=dict(identifier=self.row['id'],store_epoch=self.saved['store_epoch'],kind=self.row['kind'],text=self.row['text'],planner=planner or self.agent.reviewed_plan);fields.update(change)
        return self.m.plan(**fields)
    def test_real_planner_repeated_quiet_database_exact_selected_only_no_influence(self):
        self.m.save('preference','UNSELECTED_CANARY')
        expected=self.agent.reviewed_plan()
        for unused in range(3):
            planner=Mock(wraps=self.agent.reviewed_plan);out=self.plan(planner)
            planner.assert_called_once_with();self.assertEqual(out['plan'],expected)
            self.assertEqual(out['statement']['records'],[self.row]);self.assertEqual(out['disclosure'],PLAN_DISCLOSURE)
            self.assertNotIn('CANARY',json.dumps(out['plan']));self.assertNotIn('UNSELECTED',json.dumps(out))
            self.assertFalse(out['model_use']);self.assertFalse(out['allocation_uses_statement']);self.assertFalse(out['schedule_eligible'])
            self.assertEqual(out['effects'],[])
        self.assertEqual(self.runtime.requests,[]);self.assertEqual(self.runtime.starts,0);self.assertEqual(self.agent._history,[])
        self.assertEqual(self.b.effects(),[]);self.assertEqual(self.b.inspect_state()['grants'],[])
    def test_wrong_proof_refuses_before_planner(self):
        for fields in [dict(identifier=str(uuid.uuid4())),dict(store_epoch=str(uuid.uuid4())),dict(kind='preference'),dict(text='changed'),dict(text='\ud800')]:
            callback=Mock();
            with self.subTest(fields=repr(fields)):
                with self.assertRaises(RuntimeFault):self.plan(callback,**fields)
                callback.assert_not_called()
    def test_writer_commits_without_shared_lock_then_aba_version_refuses(self):
        def writer():
            # timeout=0 proves the retained connection has no unfinished cursor lock.
            with closing(sqlite3.connect(str(self.b.task_path),timeout=0)) as db, db:
                db.execute('BEGIN IMMEDIATE');db.execute("UPDATE meta SET value='1' WHERE key='recovery_required'")
            with closing(sqlite3.connect(str(self.b.task_path),timeout=0)) as db, db:
                db.execute("UPDATE meta SET value='0' WHERE key='recovery_required'")
            return self.agent.reviewed_plan()
        with self.assertRaisesRegex(RuntimeFault,'^local-memory-plan-unavailable-or-changed$'):self.plan(writer)
        self.assertEqual(self.m.read()['records'],[self.row])
    def test_forget_replace_and_unrelated_commit_each_refuse(self):
        for action in ['forget','replace','other']:
            with self.subTest(action=action):
                saved=self.m.save('preference','Synthetic '+action);r=saved['records'][0]
                def callback():
                    if action=='forget':self.m.forget(r['id'],saved['store_epoch'],r['kind'],r['text'])
                    elif action=='replace':self.m.replace(r['id'],saved['store_epoch'],r['kind'],r['text'],'Replacement')
                    else:self.m.save('goal','Unrelated commit')
                    return self.agent.reviewed_plan()
                with self.assertRaises(RuntimeFault):self.plan(callback,identifier=r['id'],kind=r['kind'],text=r['text'])
    def test_file_replacement_same_bytes_new_inode_refuses(self):
        def callback():
            result=self.agent.reviewed_plan();other=self.b.task_path.with_suffix('.synthetic-copy')
            shutil.copyfile(self.b.task_path,other);other.replace(self.b.task_path);return result
        with self.assertRaises(RuntimeFault):self.plan(callback)
    def test_invalid_plan_and_private_callback_error_opaque_no_model(self):
        good=self.agent.reviewed_plan()
        for poison in [dict(extra=True),dict(effects=['sent']),dict(data={'nan':float('nan')}),dict(reply='x'*24001),dict(tool='agent.chat'),dict(history_scope='retained')]:
            bad=copy.deepcopy(good);bad.update(poison)
            with self.subTest(poison=list(poison)):
                with self.assertRaises(RuntimeFault) as e:self.plan(lambda:bad)
                self.assertIsNone(e.exception.__context__)
        def private():raise OSError('PRIVATE_CALLBACK_CANARY')
        with self.assertRaises(RuntimeFault) as e:self.plan(private)
        self.assertNotIn('CANARY',repr(e.exception));self.assertIsNone(e.exception.__context__)
        self.assertEqual(self.runtime.requests,[])
    def test_real_locked_database_setup_closes_owned_connection(self):
        owned=[];original=sqlite3.connect
        def opened(*args,**kwargs):
            connection=original(*args,**kwargs);owned.append(connection);return connection
        with closing(original(str(self.b.task_path),timeout=0,isolation_level=None)) as held:
            held.execute('BEGIN EXCLUSIVE')
            try:
                with patch('imperium.broker.sqlite3.connect',side_effect=opened):
                    with self.assertRaises(sqlite3.OperationalError):
                        with database(self.b.task_path):self.fail('locked helper unexpectedly entered')
                self.assertEqual(len(owned),1)
                for connection in owned:
                    try:
                        with self.assertRaises(sqlite3.ProgrammingError):connection.execute('SELECT 1')
                    finally:connection.close()
            finally:held.execute('ROLLBACK')
    def test_busy_real_agent_refuses_then_fresh_request_works(self):
        self.agent._serial.acquire()
        try:
            with self.assertRaises(RuntimeFault):self.plan()
        finally:self.agent._serial.release()
        self.assertEqual(self.plan()['status'],'local-memory-plan')

class PlanHTTPTests(unittest.TestCase):
    setUp=helpers.ChatHTTPTests.setUp
    tearDown=helpers.ChatHTTPTests.tearDown
    post=helpers.ChatHTTPTests.post
    def test_closed_http_exact_selection_and_no_automatic_use(self):
        saved=self.post(dict(cmd='local-memory-save',kind='preference',text='Synthetic HTTP CANARY'))[1];row=saved['records'][0]
        fields=dict(cmd='local-memory-plan',selection_proof=row['selection_proof'],id=row['id'],store_epoch=saved['store_epoch'],kind=row['kind'],text=row['text'])
        self.assertEqual(self.post(dict(fields,extra=True))[0],400)
        out=self.post(fields)[1];self.assertEqual(out['status'],'local-memory-plan');self.assertEqual(out['statement']['records'],[row])
        self.assertNotIn('CANARY',json.dumps(out['plan']));self.assertEqual(self.predictor.requests,[]);self.assertEqual(self.predictor.starts,0)
        self.post(dict(cmd='local-memory-forget',**{k:v for k,v in fields.items() if k!='cmd'}))
        self.assertEqual(self.post(fields)[1]['status'],'rejected')

import subprocess
from tests.test_local_user_memory import SCRIPT as MEMORY_SCRIPT
SCRIPT=MEMORY_SCRIPT.split('(async()=>{')[0]+r'''
const planButton=p=>walk(p.get('chat-transcript')).find(x=>x.textContent==='Show reviewed plan with this statement'&&typeof x.listeners.click==='function');
const planPacket=(p)=>({status:'local-memory-plan',profile:'selected-local-plan-launch-v2',statement:packet('local-memory-selected',[row()], 'none',id),plan:{status:'answered',reply:'REVIEWED_PLAN_CANARY',tool:'day.reviewed',data:{coverage:'selected reviewed inputs only'},authority:'read-only-tools',effects:[],history_scope:'explicit host plan; no model or history mutation'},model_use:false,allocation_uses_statement:false,selection_scope:'this-response-only',effects:[],schedule_eligible:false,disclosure:p.run('localPlanDisclosure')});
async function prepared(){const p=await page();await send(p,'show local memory');p.handlers['local-memory-plan']=()=>planPacket(p);return p;}
(async()=>{
 const out={};
 {const p=await prepared(),b=planButton(p);await b.listeners.click();await b.listeners.click();out.valid={text:p.get('chat-transcript').textContent,request:p.calls.find(x=>x.cmd==='local-memory-plan'),calls:p.calls.map(x=>x.cmd),busy:p.run('chatBusy'),disabled:b.disabled};}
 out.poison=[];
 for(const poison of [v=>({...v,extra:true}),v=>({...v,model_use:true}),v=>({...v,allocation_uses_statement:true}),v=>({...v,plan:{...v.plan,effects:['sent']}}),v=>({...v,plan:{...v.plan,extra:true}}),v=>({...v,statement:{...v.statement,records:[row('PRIVATE_CANARY')]}}),v=>({...v,statement:{...v.statement,store_epoch:id}}),v=>({...v,disclosure:'PRIVATE_CANARY'})]){const p=await prepared();p.handlers['local-memory-plan']=()=>poison(planPacket(p));await planButton(p).listeners.click();out.poison.push(p.get('chat-transcript').textContent);}
 out.stale=[];
 for(const action of [p=>p.run('clearChat()'),p=>p.run('stopModel()'),p=>send(p,'show local memory'),p=>p.run('selectAttachment({id:"00000000-0000-4000-8000-000000000004",filename:"synthetic.txt",kind:"text",eligible:true})')]){const p=await prepared(),b=planButton(p);await action(p);await b.listeners.click();out.stale.push(p.calls.filter(x=>x.cmd==='local-memory-plan').length);}
 out.late=[];
 for(const action of [p=>p.run('clearChat()'),p=>p.run('stopModel()')]){const p=await prepared(),d=deferred();p.handlers['local-memory-plan']=()=>d.promise;const pending=planButton(p).listeners.click();await flush();await action(p);d.resolve(planPacket(p));await pending;out.late.push({text:p.get('chat-transcript').textContent,busy:p.run('chatBusy')});}
 {const p=await prepared(),d=deferred();p.handlers['local-memory-plan']=()=>d.promise;const pending=planButton(p).listeners.click();await flush();await p.run('clearChat()');const newer=deferred();p.handlers['local-memory-list']=()=>newer.promise;const next=send(p,'show local memory');await flush();d.resolve(planPacket(p));await pending;out.newBusy=p.run('chatBusy');newer.resolve(packet('local-memory-list',[row()]));await next;out.finalBusy=p.run('chatBusy');}
 {const p=await prepared();await find(p).listeners.click();await planButton(p).listeners.click();out.afterForget=p.calls.filter(x=>x.cmd==='local-memory-plan').length;}
 process.stdout.write(JSON.stringify(out));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
'''
class PlanDOMTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        r=subprocess.run(['node','-e',SCRIPT,str(Path(__file__).resolve().parents[1]/'ui/app.js')],capture_output=True,text=True,timeout=20)
        if r.returncode or not r.stdout:raise AssertionError(r.stderr)
        cls.v=json.loads(r.stdout)
    def test_exact_explicit_one_shot_and_separate_unapplied_context(self):
        v=self.v['valid'];self.assertIn('REVIEWED_PLAN_CANARY',v['text']);self.assertIn(PLAN_DISCLOSURE,v['text'])
        self.assertEqual(v['request'],dict(selection_proof='f'*64,cmd='local-memory-plan',id='00000000-0000-4000-8000-000000000001',store_epoch='00000000-0000-4000-8000-000000000002',kind='preference',text=' Synthetic cafe\u0301 '))
        self.assertEqual(v['calls'],['model-status','local-memory-list','local-memory-plan']);self.assertFalse(v['busy']);self.assertTrue(v['disabled'])
    def test_poison_and_invalidated_or_late_selection_never_publishes(self):
        for text in self.v['poison']:self.assertNotIn('REVIEWED_PLAN_CANARY',text);self.assertNotIn('PRIVATE_CANARY',text)
        self.assertEqual(self.v['stale'],[0]*4);self.assertEqual(self.v['afterForget'],0)
        for row in self.v['late']:self.assertNotIn('REVIEWED_PLAN_CANARY',row['text']);self.assertFalse(row['busy'])
        self.assertTrue(self.v['newBusy']);self.assertFalse(self.v['finalBusy'])
