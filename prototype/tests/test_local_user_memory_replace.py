"""Explicit local-note supersession; owned stores/HTTP and synthetic text only."""
from contextlib import contextmanager
import tempfile,unittest,uuid
from unittest.mock import patch
from imperium.broker import Broker,Rejected,database
from imperium.local_user_memory import LocalUserMemory
from imperium.runtime import RuntimeFault
from tests import test_web_chat as helpers

class ReplaceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.broker=Broker(self.temp.name);self.memory=LocalUserMemory(self.broker)
        self.saved=self.memory.save('preference',' Synthetic old note ');self.row=self.saved['records'][0]
    def replace(self,**kw):
        fields=dict(identifier=self.row['id'],store_epoch=self.saved['store_epoch'],kind=self.row['kind'],text=self.row['text'],new_text='  Synthetic new cafe\u0301 note ');fields.update(kw)
        return self.memory.replace(**fields)
    def test_atomic_supersession_retains_old_bytes_and_no_external_authority(self):
        out=self.replace();new=out['records'][0]
        self.assertEqual((out['status'],out['target_id'],out['local_change']),('local-memory-replaced',self.row['id'],'superseded'))
        self.assertNotEqual(new['id'],self.row['id']);self.assertEqual(new['kind'],self.row['kind']);self.assertEqual(new['text'],'  Synthetic new cafe\u0301 note ')
        self.assertEqual(LocalUserMemory(Broker(self.temp.name)).read()['records'],[new]);self.assertFalse(out['model_use']);self.assertEqual(out['external_effects'],[])
        with database(self.broker.task_path) as db:
            self.assertEqual(db.execute('SELECT text,forgotten FROM local_user_statements WHERE id=?',(self.row['id'],)).fetchone()[:],(self.row['text'],1))
            self.assertEqual(db.execute('SELECT old_id,new_id FROM local_user_supersessions').fetchone()[:],(self.row['id'],new['id']))
        self.assertEqual(self.broker.effects(),[]);self.assertEqual(self.broker.inspect_state()['grants'],[])
        with self.assertRaises(Rejected):self.broker.source_snapshot(new['id'])
        with self.assertRaisesRegex(RuntimeFault,'^local-memory-replace-not-applied$'):self.replace()
        self.assertEqual(len(self.memory.read()['records']),1)
    def test_wrong_current_receipt_and_invalid_new_text_never_mutate(self):
        for change in [dict(identifier=str(uuid.uuid4())),dict(store_epoch=str(uuid.uuid4())),dict(kind='goal'),dict(text='different'),dict(new_text=''),dict(new_text='x\ny'),dict(new_text='\ud800'),dict(new_text='é'*257)]:
            with self.subTest(change=repr(change)):
                with self.assertRaises(RuntimeFault):self.replace(**change)
                self.assertEqual(self.memory.read()['records'],[self.row])
        self.memory.forget(self.row['id'],self.saved['store_epoch'],self.row['kind'],self.row['text'])
        with self.assertRaisesRegex(RuntimeFault,'^local-memory-replace-not-applied$'):self.replace()
    def test_capacity_failure_preserves_old_current_row(self):
        for i in range(99):self.memory.save('goal','Synthetic '+str(i))
        with self.assertRaisesRegex(RuntimeFault,'^local-memory-retention-limit$'):self.replace()
        self.assertIn(self.row,self.memory.read()['records'])
        with database(self.broker.task_path) as db:self.assertEqual(db.execute('SELECT count(*) FROM local_user_supersessions').fetchone()[0],0)
    def test_mid_transaction_link_failure_rolls_back_new_and_old(self):
        with database(self.broker.task_path) as db:db.execute("CREATE TRIGGER synthetic_link_failure BEFORE INSERT ON local_user_supersessions BEGIN SELECT RAISE(ABORT,'PRIVATE_CANARY'); END")
        with self.assertRaisesRegex(RuntimeFault,'^local-memory-unavailable-or-outcome-unknown$') as e:self.replace()
        self.assertIsNone(e.exception.__context__);self.assertNotIn('CANARY',repr(e.exception))
        self.assertEqual(self.memory.read()['records'],[self.row])
        with database(self.broker.task_path) as db:self.assertEqual(db.execute('SELECT count(*) FROM local_user_statements').fetchone()[0],1)
    def test_lost_receipt_after_commit_is_unknown_and_old_retry_refuses(self):
        @contextmanager
        def committed_error(path):
            with database(path) as db:yield db
            raise OSError('PRIVATE_POSTCOMMIT_CANARY')
        with patch('imperium.local_user_memory.database',committed_error):
            with self.assertRaisesRegex(RuntimeFault,'^local-memory-unavailable-or-outcome-unknown$') as e:self.replace()
        self.assertIsNone(e.exception.__context__);current=self.memory.read()['records'];self.assertEqual(len(current),1);self.assertNotEqual(current[0]['id'],self.row['id'])
        with self.assertRaisesRegex(RuntimeFault,'^local-memory-replace-not-applied$'):self.replace()
        with database(self.broker.task_path) as db:self.assertEqual(db.execute('SELECT count(*) FROM local_user_statements').fetchone()[0],2)
    def test_busy_and_recovery(self):
        with self.broker.ownership():
            with self.assertRaisesRegex(RuntimeFault,'^local-memory-busy-not-applied$'):self.replace()
        with database(self.broker.task_path) as db:db.execute("UPDATE meta SET value='1' WHERE key='recovery_required'")
        with self.assertRaisesRegex(RuntimeFault,'^local-memory-store-not-applied$'):self.replace()

    def test_real_sqlite_lock_before_begin_is_definitely_not_applied(self):
        with database(self.broker.task_path) as db:
            db.execute('BEGIN IMMEDIATE')
            for call in [self.replace,lambda:self.memory.save('goal','Blocked')]:
                with self.assertRaisesRegex(RuntimeFault,'^local-memory-busy-not-applied$'):call()
        self.assertEqual(self.memory.read()['records'],[self.row])

class ReplaceHTTPTests(unittest.TestCase):
    setUp=helpers.ChatHTTPTests.setUp
    tearDown=helpers.ChatHTTPTests.tearDown
    post=helpers.ChatHTTPTests.post
    def test_closed_route_exact_max_utf8_replacement_and_no_model_history(self):
        saved=self.post({'cmd':'local-memory-save','kind':'goal','text':'é'*256})[1];row=saved['records'][0]
        fields=dict(cmd='local-memory-replace',selection_proof=row['selection_proof'],id=row['id'],store_epoch=saved['store_epoch'],kind=row['kind'],text=row['text'],new_text='ê'*256)
        self.assertEqual(self.post(dict(fields,grant=True))[0],400)
        status,out=self.post(fields);self.assertEqual(status,200);self.assertEqual(out['status'],'local-memory-replaced');self.assertEqual(out['records'][0]['text'],'ê'*256)
        self.assertEqual(self.post(fields)[1]['reason'],'local-memory-replace-not-applied')
        self.assertEqual(self.post({'cmd':'local-memory-list'})[1]['records'],out['records'])
        self.assertEqual(self.predictor.requests,[]);self.assertEqual(self.predictor.starts,0);self.assertEqual(self.server.companion._history,[])


import json,subprocess
from pathlib import Path
from tests.test_chat_start import _DRIVER
SCRIPT=_DRIVER.split('(async()=>{')[0]+r'''
const walk=n=>[n,...n.children.flatMap(walk)];
const id='00000000-0000-4000-8000-000000000001',next='00000000-0000-4000-8000-000000000003',epoch='00000000-0000-4000-8000-000000000002';
const retention='Local store until explicit exclusion; exclusion is not physical purge. Clear chat does not forget memory. At most 100 retained statements, including excluded ones; exclusion does not free this limit.';
const row={id,kind:'preference',text:' Synthetic old note ',selection_proof:'f'.repeat(64)};
const packet=(status,records,change='none',target=null)=>({status,profile:'local-user-statements-launch-v2',store_epoch:epoch,scope:'this-local-Imperium-state',authority:'caller-authored-context-only',world_truth:'not-verified',completion:'not-tracked',local_change:change,records,target_id:target,retention,model_use:false,external_effects:[]});
const replaced=text=>packet('local-memory-replaced',[{id:next,kind:'preference',text,selection_proof:'f'.repeat(64)}],'superseded',id);
const button=(p,text)=>walk(p.get('chat-transcript')).find(x=>x.textContent===text&&typeof x.listeners.click==='function');
async function send(p,text='show local memory'){p.get('chat-text').value=text;await p.run('sendChat({preventDefault(){}})');}
async function page(){const p=await boot();p.handlers['local-memory-list']=()=>packet('local-memory-list',[row]);p.handlers['local-memory-replace']=x=>replaced(x.new_text);p.handlers['local-memory-forget']=()=>packet('local-memory-forgotten',[],'retrieval-excluded',id);return p;}
async function pick(p){await send(p);const b=button(p,'Replace this local statement');b.listeners.click();return b;}
(async()=>{
 const out={};
 {const p=await page();await send(p);const before=p.calls.length;const b=button(p,'Replace this local statement');b.listeners.click();out.chooseCalls=p.calls.length-before;out.prefill=p.get('chat-text').value;out.chosen=p.get('chat-transcript').textContent;await send(p,'replace local note:  Synthetic cafe\u0301 revised ');out.request=p.calls.find(x=>x.cmd==='local-memory-replace');out.success=p.get('chat-transcript').textContent;out.commands=p.calls.map(x=>x.cmd);out.busy=p.run('chatBusy');out.oldDisabled=b.disabled;}
 out.noSelection=[];
 for(const text of ['replace local note: SECRET_CANARY','replace my local notes: SECRET_CANARY','please replace the note: SECRET_CANARY']){const p=await page();p.run('modelState="ready"');await send(p,text);out.noSelection.push(p.calls.map(x=>x.cmd));}
 out.stale=[];
 const actions={clear:p=>p.run('clearChat()'),stop:p=>p.run('stopModel()'),other:p=>send(p),select:p=>p.run('selectAttachment({id:"00000000-0000-4000-8000-000000000009",filename:"synthetic.txt",kind:"text",eligible:true})')};
 for(const [name,act] of Object.entries(actions)){const p=await page(),b=await pick(p);await act(p);const before=p.calls.length;b.listeners.click();await send(p,'replace local note: STALE_CANARY');out.stale.push({name,extra:p.calls.slice(before).filter(x=>x.cmd==='local-memory-replace'||x.cmd==='agent-chat').length,disabled:b.disabled,edit:p.run('localMemoryEdit')});}
 {const p=await page();await send(p);const b=button(p,'Replace this local statement');await button(p,'Forget this local statement').listeners.click();b.listeners.click();out.afterForget={disabled:b.disabled,edit:p.run('localMemoryEdit')};}
 out.bad=[];
 for(const bad of [p=>({...p,target_id:next}),p=>({...p,store_epoch:next}),p=>({...p,records:[{...p.records[0],id}]}),p=>({...p,records:[{...p.records[0],text:'PRIVATE_CANARY'}]}),p=>({...p,records:[{...p.records[0],kind:'goal'}]}),p=>({...p,model_use:true}),p=>({...p,extra:true})]){const p=await page();await pick(p);p.handlers['local-memory-replace']=x=>bad(replaced(x.new_text));await send(p,'replace local note: New synthetic');out.bad.push(p.get('chat-transcript').textContent);}
 out.late=[];
 for(const name of ['clear','stop']){const p=await page();await pick(p);const d=deferred();p.handlers['local-memory-replace']=()=>d.promise;const pending=send(p,'replace local note: New synthetic');await flush();await actions[name](p);d.resolve(replaced(' New synthetic'));await pending;out.late.push({name,text:p.get('chat-transcript').textContent,busy:p.run('chatBusy')});}
 {const p=await page();await pick(p);p.handlers['local-memory-replace']=()=>{throw Error('PRIVATE_CANARY')};await send(p,'replace local note: New synthetic');out.unknown=p.get('chat-transcript').textContent;out.unknownCount=p.calls.filter(x=>x.cmd==='local-memory-replace').length;}
 process.stdout.write(JSON.stringify(out));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
'''

class ReplaceDOMTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        r=subprocess.run(['node','-e',SCRIPT,str(Path(__file__).resolve().parents[1]/'ui/app.js')],capture_output=True,text=True,timeout=20)
        if r.returncode or not r.stdout:raise AssertionError(r.stderr)
        cls.v=json.loads(r.stdout)
    def test_selection_is_readonly_own_turn_works_and_exact_receipt(self):
        v=self.v;self.assertEqual(v['chooseCalls'],0);self.assertEqual(v['prefill'],'replace local note:');self.assertIn('No write or AI request has occurred',v['chosen'])
        self.assertEqual(v['request'],dict(selection_proof='f'*64,cmd='local-memory-replace',id='00000000-0000-4000-8000-000000000001',store_epoch='00000000-0000-4000-8000-000000000002',kind='preference',text=' Synthetic old note ',new_text='  Synthetic cafe\u0301 revised '))
        self.assertIn('Replaced your local statement',v['success']);self.assertIn('Superseded by the newly saved statement',v['success']);self.assertTrue(v['oldDisabled']);self.assertFalse(v['busy'])
        self.assertEqual(v['commands'],['model-status','local-memory-list','local-memory-replace'])
    def test_stale_bad_late_no_selection_unknown_never_falls_back_or_retries(self):
        for commands in self.v['noSelection']:self.assertEqual(commands,['model-status'])
        for item in self.v['stale']:self.assertEqual((item['extra'],item['disabled'],item['edit']),(0,True,None),item['name'])
        self.assertEqual(self.v['afterForget'],dict(disabled=True,edit=None))
        for text in self.v['bad']:self.assertNotIn('Replaced your local statement',text);self.assertNotIn('PRIVATE_CANARY',text)
        for item in self.v['late']:self.assertNotIn('Replaced your local statement',item['text']);self.assertFalse(item['busy'])
        self.assertNotIn('PRIVATE_CANARY',self.v['unknown']);self.assertIn('outcome is unknown',self.v['unknown']);self.assertEqual(self.v['unknownCount'],1)
