"""Peer adversarial probes: one selected local statement beside the reviewed plan.

Disposable brokers/SQLite files, a REAL AgentSession reviewed plan over a REAL admitted
reviewed obligation (granted fixture source), owned writer connections, and the fake Node
DOM driver. No model inference, browser, account, external network, install or settings.
The statement is shown beside the plan; it is never an allocation input.
"""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest
import uuid
from datetime import datetime, timezone

from imperium.agent_session import AgentSession
from imperium.broker import Broker, database
from imperium.local_user_memory import LocalUserMemory
from imperium.reviewed_obligations import ReviewedObligations
from imperium.runtime import RuntimeFault
from tests import test_web_chat as helpers
from tests.test_chat_start import _DRIVER

QUOTE = 'If enrolled, essay due December 3. Registration is NOT confirmed.'
HUMAN = dict(title='Essay', role='assignment-due', qualifier=None, applicability='applicable', signup='not-required',
             time_form='instant', date=None, start=None, end=None, earliest='2030-12-03T14:00:00Z',
             deadline='2030-12-03T18:00:00Z', minutes=60, priority=1, state='open', work_key='course:essay')
REASON = 'local-memory-plan-unavailable-or-changed'
FIXED = datetime(2030, 12, 3, 12, 0, 0, tzinfo=timezone.utc)   # fixed instant: replies embed the planner clock


class Base(unittest.TestCase):
    legacy = False

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='imperium-plan-peer-')
        self.addCleanup(self.tmp.cleanup)
        self.b = Broker(self.tmp.name)
        if self.legacy:
            with database(self.b.task_path) as db:                              # pre-migration shape: no projection/canvas keys
                db.execute('''CREATE TABLE reviewed_obligations(id TEXT PRIMARY KEY, source_id TEXT NOT NULL, grant_id TEXT NOT NULL,
                    generation INTEGER NOT NULL, revision TEXT NOT NULL, sha256 TEXT NOT NULL, store_epoch TEXT NOT NULL,
                    citation TEXT NOT NULL, quote TEXT NOT NULL, human TEXT NOT NULL, forgotten INTEGER NOT NULL DEFAULT 0)''')
        else:
            self.admit_reviewed()
        self.m = LocalUserMemory(self.b)
        self.saved = self.m.save('goal', ' PLAN_PEER_CANARY keep mornings free ')
        self.row = self.saved['records'][0]
        self.runtime = helpers.Predictor()
        self.agent = AgentSession(self.b, self.runtime, clock=lambda: FIXED)

    def admit_reviewed(self):
        self.b.grant('course', 'source-fixture')
        self.b.register_source('fixture:review', QUOTE.encode(), 'v1', 'course')
        s = self.b.source_snapshot('fixture:review')
        citation = dict(source_id=s.source_id, revision=s.revision, sha256=s.sha256, grant_generation=s.generation,
                        start=0, end=len(s.content), offset_basis='utf8-bytes')
        ReviewedObligations(self.b).admit(str(uuid.uuid4()), citation, QUOTE, dict(HUMAN))

    def plan(self, planner=None):
        return self.m.plan(self.row['id'], self.saved['store_epoch'], self.row['kind'], self.row['text'],
                           planner or self.agent.reviewed_plan)

    def reason(self, fn):
        try:
            fn()
        except RuntimeFault as error:
            self.assertIsNone(error.__context__)
            return str(error)
        return 'ok'



class RealPlannerTests(Base):
    def test_real_reviewed_row_plan_is_quiet_repeatable_and_note_free(self):
        expected = self.agent.reviewed_plan()
        self.assertIn('Essay', json.dumps(expected))                            # the planner really read a reviewed row
        for _ in range(3):
            out = self.plan()
            self.assertEqual(out['plan'], expected)
            self.assertEqual(out['statement']['records'], [self.row])
        self.assertNotIn('PLAN_PEER_CANARY', json.dumps(out['plan']))
        self.assertEqual((self.runtime.requests, self.runtime.starts, self.agent._history), ([], 0, []))

    def test_source_grant_revoked_after_planner_validation_refuses(self):
        def planner():
            result = self.agent.reviewed_plan()                                 # planner's own validate already passed
            self.b.revoke('course')                                             # late grant change, other connection
            return result
        self.assertEqual(self.reason(lambda: self.plan(planner)), REASON)
        self.assertNotIn('Essay', json.dumps(self.agent.reviewed_plan()))       # control: the change was real

    def test_rollback_only_and_noop_writers_do_not_falsely_refuse_but_commits_do(self):
        def rollback_only():
            with closing(sqlite3.connect(str(self.b.task_path), timeout=0, isolation_level=None)) as db, db:
                db.execute('BEGIN IMMEDIATE'); db.execute("UPDATE meta SET value='1' WHERE key='recovery_required'")
                db.execute('ROLLBACK')
            return self.agent.reviewed_plan()
        self.assertEqual(self.plan(rollback_only)['status'], 'local-memory-plan')
        def noop_commit():
            with closing(sqlite3.connect(str(self.b.task_path), timeout=0, isolation_level=None)) as db, db:
                db.execute('BEGIN IMMEDIATE'); db.execute("UPDATE meta SET value=value WHERE key='nonexistent'"); db.execute('COMMIT')
            return self.agent.reviewed_plan()
        # RECORDED (§73): a committed zero-row write transaction was observed to PUBLISH: the product's own
        # retained-connection fence saw no other-connection change (no page was modified). Only the composite
        # success/refusal outcome is asserted; no connection-local counter is compared here.
        self.assertEqual(self.reason(lambda: self.plan(noop_commit)), 'ok')
        def same_value_commit():
            with closing(sqlite3.connect(str(self.b.task_path), timeout=0, isolation_level=None)) as db, db:
                db.execute('BEGIN IMMEDIATE'); db.execute("UPDATE meta SET value=value WHERE key='epoch'"); db.execute('COMMIT')
            return self.agent.reviewed_plan()
        # RECORDED (§73): an identical-bytes one-row rewrite was also observed NOT to bump data_version
        # (both pinned interpreters' SQLite builds), so it publishes. My initial expectation was wrong.
        self.assertEqual(self.reason(lambda: self.plan(same_value_commit)), 'ok')
        def real_change_commit():
            with closing(sqlite3.connect(str(self.b.task_path), timeout=0, isolation_level=None)) as db, db:
                db.execute('BEGIN IMMEDIATE'); db.execute("INSERT OR REPLACE INTO meta VALUES('peer-probe',?)", (str(uuid.uuid4()),))
                db.execute('COMMIT')
            return self.agent.reviewed_plan()
        self.assertEqual(self.reason(lambda: self.plan(real_change_commit)), REASON)   # control: a real commit refuses


class LegacySchemaTests(Base):
    legacy = True

    def test_legacy_reviewed_schema_migrates_before_baseline_without_false_refusal(self):
        with database(self.b.task_path) as db:
            before = {r[1] for r in db.execute('PRAGMA table_info(reviewed_obligations)')}
        self.assertNotIn('projection_key', before)
        first = self.plan()                                                     # migration (ALTER) happens BEFORE the fence
        with database(self.b.task_path) as db:
            after = {r[1] for r in db.execute('PRAGMA table_info(reviewed_obligations)')}
        self.assertTrue({'projection_key', 'canvas_key'} <= after)
        self.assertEqual(first['status'], 'local-memory-plan')
        self.assertEqual(self.plan()['plan'], first['plan'])


class BoundaryTests(Base):
    def test_busy_cancel_hostile_planner_packets_and_reply_bounds(self):
        with self.b.ownership():
            self.assertEqual(self.reason(self.plan), REASON)                    # phase-1 ownership busy
        def busy_planner():
            raise RuntimeFault('chat-busy')
        # RECORDED (§73): planner busy, a stale proof and a fence change share ONE reason string.
        self.assertEqual(self.reason(lambda: self.plan(busy_planner)), REASON)
        def stop_during():
            result = self.agent.reviewed_plan(); self.agent.clear(); return result
        # RECORDED (§73 L2): observed exactly 'ok'. Stop/Clear AFTER the planner returned is NOT part of the
        # server fence: the result is a valid point-in-time plan, and only the UI's chatTicket discards a late
        # reply. This is not evidence of server-side cancellation.
        self.assertEqual(self.reason(lambda: self.plan(stop_during)), 'ok')
        good = self.agent.reviewed_plan()
        for label, change in (('extra key', dict(good, extra=1)), ('effects', dict(good, effects=['x'])),
                              ('tool', dict(good, tool='context.reviewed')), ('nan', dict(good, data={'x': float('nan')})),
                              ('reply over', dict(good, reply='é' * 12000 + 'x')), ('reply nul', dict(good, reply='a\x00b')),
                              ('effects tuple', dict(good, effects=()))):
            self.assertEqual(self.reason(lambda: self.plan(lambda c=change: c)), REASON, label)
        exact = dict(good, reply='é' * 12000)                                    # exactly 24000 bytes accepted
        self.assertEqual(self.plan(lambda: exact)['plan']['reply'], 'é' * 12000)

    def test_inner_db_writer_holding_lock_at_final_phase_refuses_without_hang(self):
        held = {}
        def planner():
            result = self.agent.reviewed_plan()
            conn = sqlite3.connect(str(self.b.task_path), timeout=0, isolation_level=None)
            conn.execute('BEGIN EXCLUSIVE'); held['conn'] = conn                # still held when the final fence runs
            return result
        try:
            self.assertEqual(self.reason(lambda: self.plan(planner)), REASON)
        finally:
            held['conn'].execute('ROLLBACK'); held['conn'].close()
        self.assertEqual(self.plan()['status'], 'local-memory-plan')            # control after the lock is released


SCRIPT = _DRIVER.split('(async()=>{')[0].replace('createElement(){return new El();}',
    'createElement(tag){const e=new El();e.tag=tag;return e;}') + r'''
const walk=n=>[n,...n.children.flatMap(walk)];
const A='00000000-0000-4000-8000-00000000000a',E='00000000-0000-4000-8000-0000000000e0';
const retention='Local store until explicit exclusion; exclusion is not physical purge. Clear chat does not forget memory. At most 100 retained statements, including excluded ones; exclusion does not free this limit.';
const disclosure='This statement is shown beside the reviewed plan for this response only. It was not sent to AI or applied to scheduling. No duration, deadline, priority, completion or fixed interval was inferred from it. Nothing was scheduled or sent.';
const packet=(status,records,change='none',target=null)=>({status,profile:'local-user-statements-launch-v2',store_epoch:E,scope:'this-local-Imperium-state',authority:'caller-authored-context-only',world_truth:'not-verified',completion:'not-tracked',local_change:change,records,target_id:target,retention,model_use:false,external_effects:[]});
const row={id:A,kind:'goal',text:'Synthetic <b>bold</b> note',selection_proof:'f'.repeat(64)};
const plan={status:'answered',reply:'Plan reply <img src=x onerror=alert(1)>',tool:'day.reviewed',data:{rows:[]},authority:'read-only-tools',effects:[],history_scope:'explicit host plan; no model or history mutation'};
const good=()=>({status:'local-memory-plan',profile:'selected-local-plan-launch-v2',statement:packet('local-memory-selected',[row],'none',A),plan:{...plan},model_use:false,allocation_uses_statement:false,selection_scope:'this-response-only',effects:[],schedule_eligible:false,disclosure});
const btn=(p,t)=>walk(p.get('chat-transcript')).find(x=>x.textContent===t&&typeof x.listeners.click==='function');
async function page(value){const p=await boot();p.handlers['local-memory-list']=()=>packet('local-memory-list',[row]);p.handlers['local-memory-plan']=()=>value;p.handlers['local-memory-forget']=()=>packet('local-memory-forgotten',[],'retrieval-excluded',A);
 p.get('chat-text').value='show local memory';await p.run('sendChat({preventDefault(){}})');return p;}
const shown=p=>p.get('chat-transcript').textContent.includes('Reviewed plan · Selected statement shown separately');
(async()=>{
 const out={};
 {const p=await page(good());const b=btn(p,'Show reviewed plan with this statement'),f=btn(p,'Forget this local statement'),r=btn(p,'Replace this local statement');
  await b.listeners.click();await b.listeners.click();await f.listeners.click();r.listeners.click();
  out.good={shown:shown(p),cmds:p.calls.map(c=>c.cmd).filter(c=>c!=='model-status'),imgs:walk(p.get('chat-transcript')).filter(n=>n.tag==='img'||n.tag==='b').length,
   literal:p.get('chat-transcript').textContent.includes('<img src=x onerror=alert(1)>'),edit:p.run('localMemoryEdit'),busy:p.run('chatBusy')};}
 out.poison={};
 const mutations={
  'statement status list':v=>({...v,statement:{...v.statement,status:'local-memory-list'}}),
  'statement text drift':v=>({...v,statement:packet('local-memory-selected',[{...row,text:'Other'}],'none',A)}),
  'statement target null':v=>({...v,statement:packet('local-memory-selected',[row],'none',null)}),
  'plan tool':v=>({...v,plan:{...v.plan,tool:'context.reviewed'}}),
  'plan effects':v=>({...v,plan:{...v.plan,effects:['sent']}}),
  'plan extra':v=>({...v,plan:{...v.plan,extra:1}}),
  'plan data array':v=>({...v,plan:{...v.plan,data:[]}}),
  'outer extra':v=>({...v,extra:true}),
  'allocation true':v=>({...v,allocation_uses_statement:true}),
  'disclosure drift':v=>({...v,disclosure:disclosure+' '}),
  'schedule eligible':v=>({...v,schedule_eligible:true})};
 for(const [name,mut] of Object.entries(mutations)){const p=await page(mut(good()));await btn(p,'Show reviewed plan with this statement').listeners.click();out.poison[name]={shown:shown(p),busy:p.run('chatBusy')};}
 // Late reply after Clear is discarded and busy released for the new owner.
 {const p=await page(null);const d=deferred();p.handlers['local-memory-plan']=()=>d.promise;const pending=btn(p,'Show reviewed plan with this statement').listeners.click();await flush();
  await p.run('clearChat()');d.resolve(good());await pending;out.late={shown:shown(p),busy:p.run('chatBusy')};}
 process.stdout.write(JSON.stringify(out));
})().catch(e=>{process.stderr.write(String(e&&e.stack||e));process.exitCode=1;});
'''


class DOMTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app = Path(__file__).resolve().parents[1] / 'ui' / 'app.js'
        result = subprocess.run(['node', '-e', SCRIPT, str(app)], capture_output=True, text=True, timeout=30)
        if result.returncode or not result.stdout:
            raise AssertionError(result.stderr[-2000:])
        cls.v = json.loads(result.stdout)

    def test_actual_app_one_shot_literal_render_poison_and_late(self):
        g = self.v['good']
        self.assertTrue(g['shown'])
        self.assertEqual(g['cmds'], ['local-memory-list', 'local-memory-plan'])   # double click, Forget, Replace all inert
        self.assertEqual((g['imgs'], g['literal'], g['edit'], g['busy']), (0, True, None, False))
        for name, item in self.v['poison'].items():
            self.assertEqual(item, {'shown': False, 'busy': False}, name)
        self.assertEqual(self.v['late'], {'shown': False, 'busy': False})


if __name__ == '__main__':
    unittest.main()
