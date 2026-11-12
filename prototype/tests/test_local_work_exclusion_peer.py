"""Peer adversarial probes: one explicit UTC flexible-work exclusion from a selected note row.

Disposable brokers/SQLite (every owned connection closed), REAL localhost HTTP via the
disposable test server with a FIXED agent clock, a real admitted reviewed obligation, the
immutable 80b3b9f sources exec'd in memory, and the fake Node DOM. No model, browser,
account, external network, install or settings. The window comes from explicit user fields,
never from the note text; it is not persisted, a calendar event or verified unavailability.
"""
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import types
import unittest
import uuid

from imperium.agent_session import AgentSession
from imperium.broker import Broker
from imperium.local_user_memory import LocalUserMemory
from imperium.reviewed_obligations import ReviewedObligations
from imperium.runtime import RuntimeFault
from tests import test_web_chat as helpers
from tests.test_chat_start import _DRIVER

BASE = Path(__file__).resolve().parents[1]
FIXED = datetime(2030, 12, 3, 12, 0, 0, tzinfo=timezone.utc)
QUOTE = 'If enrolled, essay due December 3. Registration is NOT confirmed.'
HUMAN = dict(title='Essay', role='assignment-due', qualifier=None, applicability='applicable', signup='not-required',
             time_form='instant', date=None, start=None, end=None, earliest='2030-12-03T14:00:00Z',
             deadline='2030-12-03T18:00:00Z', minutes=60, priority=1, state='open', work_key='course:essay')
REASON = 'local-memory-window-plan-unavailable-or-changed'


def admit(broker):
    broker.grant('course', 'source-fixture')
    broker.register_source('fixture:review', QUOTE.encode(), 'v1', 'course')
    s = broker.source_snapshot('fixture:review')
    citation = dict(source_id=s.source_id, revision=s.revision, sha256=s.sha256, grant_generation=s.generation,
                    start=0, end=len(s.content), offset_basis='utf8-bytes')
    ReviewedObligations(broker).admit(str(uuid.uuid4()), citation, QUOTE, dict(HUMAN))


def old_module(name):
    """Load one module from the immutable accepted commit into the imperium package namespace."""
    text = subprocess.run(['git', 'show', '80b3b9f:prototype/imperium/%s.py' % name], cwd=BASE,
                          capture_output=True, text=True, check=True).stdout
    module = types.ModuleType('imperium._peer_old_' + name)
    module.__package__, module.__file__ = 'imperium', str(BASE / 'imperium' / (name + '.py'))
    exec(compile(text, 'old_' + name, 'exec'), module.__dict__)
    return module


def work_blocks(proposal):
    return [(b['start'], b['end']) for b in proposal['blocks'] if b['kind'] == 'work']


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='imperium-exclusion-peer-')
        self.addCleanup(self.tmp.cleanup)
        self.b = Broker(self.tmp.name)
        admit(self.b)
        self.m = LocalUserMemory(self.b)
        self.saved = self.m.save('preference', ' I keep 2pm-6pm free (NOT parsed) ')
        self.row = self.saved['records'][0]
        self.clock = [FIXED]
        self.agent = AgentSession(self.b, helpers.Predictor(), clock=lambda: self.clock[0])

    def window(self, start, end, planner=None, current=None):
        return self.m.window_plan(self.row['id'], self.saved['store_epoch'], self.row['kind'], self.row['text'],
                                  start, end, planner or self.agent.reviewed_plan, current or self.agent.planning_guard())

    def reason(self, fn):
        try:
            fn()
        except RuntimeFault as error:
            self.assertIsNone(error.__context__)
            return str(error)
        return 'ok'


class DefaultPathTests(Base):
    def test_agent_and_reviewed_default_paths_equal_immutable_80b3b9f(self):
        old_agent = old_module('agent_session').AgentSession(self.b, helpers.Predictor(), clock=lambda: FIXED)
        self.assertEqual(self.agent.reviewed_plan(), old_agent.reviewed_plan())
        old_reviewed = old_module('reviewed_obligations').ReviewedObligations(self.b)
        ids = [r['id'] for r in ReviewedObligations(self.b).inspect(100)['items']]
        now, until = '2030-12-03T12:00:00Z', '2030-12-04T12:00:00Z'
        self.assertEqual(ReviewedObligations(self.b).propose(ids, now, until), old_reviewed.propose(ids, now, until))
        self.assertNotIn('work_exclusion', json.dumps(self.agent.reviewed_plan()))


class ApplicationTests(Base):
    def test_known_allocation_unmet_edges_and_no_effect_windows_over_real_reviewed_source(self):
        base = self.agent.reviewed_plan()['data']['proposal']
        self.assertEqual(work_blocks(base), [('2030-12-03T14:00:00Z', '2030-12-03T15:00:00Z')])
        cases = {
            ('2030-12-03T14:00:00Z', '2030-12-03T17:30:00Z'): ([('2030-12-03T17:30:00Z', '2030-12-03T18:00:00Z')], [30]),
            ('2030-12-03T14:00:00Z', '2030-12-03T18:00:00Z'): ([], [60]),
            ('2030-12-03T15:00:00Z', '2030-12-03T16:00:00Z'): ([('2030-12-03T14:00:00Z', '2030-12-03T15:00:00Z')], []),  # ends AT start
            ('2030-12-03T12:00:00Z', '2030-12-03T14:00:00Z'): ([('2030-12-03T14:00:00Z', '2030-12-03T15:00:00Z')], []),  # starts AT now
            ('2030-12-03T19:00:00Z', '2030-12-04T12:00:00Z'): ([('2030-12-03T14:00:00Z', '2030-12-03T15:00:00Z')], []),  # ends AT until
        }
        for (start, end), (blocks, unmet) in cases.items():
            out = self.window(start, end)
            proposal = out['plan']['data']['proposal']
            self.assertEqual(work_blocks(proposal), blocks, (start, end))
            self.assertEqual([u['remaining_minutes'] for u in proposal['unmet']], unmet, (start, end))
            self.assertEqual((proposal['work_exclusion'], out['work_exclusion']), ({'start': start, 'end': end},) * 2)
            self.assertEqual((out['persisted'], out['allocation_uses_statement'], out['allocation_uses_explicit_window']), (False, False, True))
            self.assertNotIn('NOT parsed', json.dumps(out['plan']))              # note text never reaches the plan
        # Refusals: before now (current minute floor with a seconds-precise clock), after until, inverted.
        self.clock[0] = FIXED.replace(second=30)
        for start, end in (('2030-12-03T12:00:00Z', '2030-12-03T13:00:00Z'), ('2030-12-03T13:00:00Z', '2030-12-04T12:01:00Z'),
                           ('2030-12-03T15:00:00Z', '2030-12-03T14:00:00Z')):
            self.assertEqual(self.reason(lambda: self.window(start, end)), REASON, (start, end))

    def test_hostile_planners_that_ignore_or_violate_the_window_are_refused(self):
        start, end = '2030-12-03T14:00:00Z', '2030-12-03T15:00:00Z'
        honest = self.agent.reviewed_plan(dict(start=start, end=end))
        default = self.agent.reviewed_plan()
        def ignoring(window):
            return default                                                      # drops the window entirely
        def outer_only(window):
            plan = json.loads(json.dumps(default)); plan['data']['work_exclusion'] = dict(window); return plan
        def overlapping(window):
            plan = json.loads(json.dumps(honest))
            plan['data']['proposal']['blocks'] = [dict(id='w', title='Essay', start=start, end=end, kind='work')]
            return plan
        def drifted(window):
            plan = json.loads(json.dumps(honest)); plan['data']['proposal']['work_exclusion']['end'] = '2030-12-03T15:01:00Z'; return plan
        for planner in (ignoring, outer_only, overlapping, drifted):
            self.assertEqual(self.reason(lambda: self.window(start, end, planner)), REASON, planner.__name__)
        def fixed_inside(window):
            plan = json.loads(json.dumps(honest))
            plan['data']['proposal']['blocks'].append(dict(id='f', title='Class', start=start, end=end, kind='fixed'))
            return plan
        self.assertEqual(self.reason(lambda: self.window(start, end, fixed_inside)), 'ok')   # fixed may overlap

    def test_generation_clear_db_commit_and_clock_advance_during_planning_refuse(self):
        start, end = '2030-12-03T14:00:00Z', '2030-12-03T15:00:00Z'
        def clear_after(window):
            out = self.agent.reviewed_plan(window); self.agent.clear(); return out
        def commit_after(window):
            out = self.agent.reviewed_plan(window)
            with closing(sqlite3.connect(str(self.b.task_path), timeout=0, isolation_level=None)) as db:
                db.execute("INSERT OR REPLACE INTO meta VALUES('peer-probe',?)", (str(uuid.uuid4()),))
            return out
        def clock_advance(window):
            self.clock[0] = datetime(2030, 12, 3, 14, 30, tzinfo=timezone.utc)   # now passes the window start
            return self.agent.reviewed_plan(window)
        for planner in (clear_after, commit_after, clock_advance):
            self.clock[0] = FIXED
            self.assertEqual(self.reason(lambda: self.window(start, end, planner)), REASON, planner.__name__)
        self.clock[0] = FIXED
        self.assertEqual(self.window(start, end)['status'], 'local-memory-window-plan')   # control

    def test_no_reviewed_rows_refuses_instead_of_echoing_applied(self):
        with tempfile.TemporaryDirectory(prefix='imperium-exclusion-empty-') as empty:
            b = Broker(empty); m = LocalUserMemory(b); saved = m.save('goal', 'Synthetic')
            agent = AgentSession(b, helpers.Predictor(), clock=lambda: FIXED)
            row = saved['records'][0]
            self.assertEqual(self.reason(lambda: m.window_plan(row['id'], saved['store_epoch'], row['kind'], row['text'],
                '2030-12-03T14:00:00Z', '2030-12-03T15:00:00Z', agent.reviewed_plan, agent.planning_guard())), REASON)
            self.assertNotIn('work_exclusion', json.dumps(agent.reviewed_plan()))


class HTTPTests(unittest.TestCase):
    setUp = helpers.ChatHTTPTests.setUp
    tearDown = helpers.ChatHTTPTests.tearDown
    post = helpers.ChatHTTPTests.post

    def test_time_only_route_rejects_implicit_or_foreign_fields_and_keeps_fixed_blocks(self):
        admit(self.server.broker)
        self.server.agent.clock = lambda: FIXED
        ordinary = self.post({'cmd':'reviewed-day-plan'})[1]
        scoped=self.post({'cmd':'reviewed-calendar-comparison'})[1]
        self.assertNotIn('planning_window',ordinary['data'])
        self.assertEqual(scoped['data']['planning_window'],
                         dict(start='2030-12-03T12:00:00Z',end='2030-12-04T12:00:00Z'))
        self.assertEqual(scoped['data']['proposal'],ordinary['data']['proposal'])
        fields = dict(cmd='reviewed-day-exclusion',start='2030-12-03T14:00:00Z',
                      end='2030-12-03T17:30:00Z',human_confirmed=True)
        for change in (dict(human_confirmed=False),dict(calendar_id='foreign'),
                       dict(start='2030-12-03T14:00:01Z'),dict(end='2030-12-04T23:00:00Z')):
            status, body = self.post(dict(fields,**change))
            self.assertTrue(status==400 or body.get('status')=='rejected',change)
        status, result = self.post(fields)
        self.assertEqual((status,result['status'],result['effects']),(200,'answered',[]))
        self.assertEqual(result['data']['planning_window'],
                         dict(start='2030-12-03T12:00:00Z',end='2030-12-04T12:00:00Z'))
        proposal=result['data']['proposal']
        self.assertEqual(work_blocks(proposal), [('2030-12-03T17:30:00Z','2030-12-03T18:00:00Z')])
        fixed=lambda plan:[row for row in plan['blocks'] if row['kind']=='fixed']
        self.assertEqual(fixed(proposal),fixed(ordinary['data']['proposal']))
        self.assertEqual(self.post({'cmd':'reviewed-day-plan'})[1],ordinary)
        self.assertEqual((self.predictor.requests,self.predictor.starts,self.server.companion._history),([],0,[]))

    def test_actual_http_success_over_reviewed_source_and_closed_route(self):
        admit(self.server.broker)
        self.server.agent.clock = lambda: FIXED
        saved = self.post({'cmd': 'local-memory-save', 'kind': 'goal', 'text': 'Synthetic window note'})[1]
        row = saved['records'][0]
        fields = dict(cmd='local-memory-window-plan', selection_proof=row['selection_proof'], id=row['id'], store_epoch=saved['store_epoch'], kind='goal',
                      text=row['text'], start='2030-12-03T14:00:00Z', end='2030-12-03T17:30:00Z')
        for change in ({'start': None}, {'end': 7}, {'note_times': 'x'}, {'start': '2030-12-03T14:00Z'}):
            status, body = self.post(dict(fields, **change))
            self.assertTrue(status == 400 or body.get('status') == 'rejected', change)
        status, out = self.post(fields)
        self.assertEqual((status, out['status'], out['profile']), (200, 'local-memory-window-plan', 'selected-work-exclusion-launch-v2'))
        proposal = out['plan']['data']['proposal']
        self.assertEqual(work_blocks(proposal), [('2030-12-03T17:30:00Z', '2030-12-03T18:00:00Z')])
        self.assertEqual([u['remaining_minutes'] for u in proposal['unmet']], [30])
        self.assertEqual(self.post({'cmd': 'local-memory-list'})[1]['records'], [row])   # nothing persisted
        plain = self.post({'cmd': 'reviewed-day-plan'})[1]
        self.assertNotIn('work_exclusion', json.dumps(plain))                          # old path unchanged
        self.assertEqual((self.predictor.requests, self.predictor.starts, self.server.companion._history), ([], 0, []))


SCRIPT = _DRIVER.split('(async()=>{')[0].replace('createElement(){return new El();}',
    'createElement(tag){const e=new El();e.tag=tag;return e;}') + r'''
const walk=n=>[n,...n.children.flatMap(walk)];
const A='00000000-0000-4000-8000-00000000000a',E='00000000-0000-4000-8000-0000000000e0';
const retention='Local store until explicit exclusion; exclusion is not physical purge. Clear chat does not forget memory. At most 100 retained statements, including excluded ones; exclusion does not free this limit.';
const planDisclosure='This statement is shown beside the reviewed plan for this response only. It was not sent to AI or applied to scheduling. No duration, deadline, priority, completion or fixed interval was inferred from it. Nothing was scheduled or sent.';
const winDisclosure='Only the UTC window you entered was applied to flexible reviewed work for this proposal. It was not inferred from the statement; fixed events, deadlines and priorities were not changed. This is not a calendar event or verified unavailability. Nothing was saved, scheduled or sent.';
const packet=(status,records,change='none',target=null)=>({status,profile:'local-user-statements-launch-v2',store_epoch:E,scope:'this-local-Imperium-state',authority:'caller-authored-context-only',world_truth:'not-verified',completion:'not-tracked',local_change:change,records,target_id:target,retention,model_use:false,external_effects:[]});
const row={id:A,kind:'goal',text:'Busy 2pm to 6pm 2030-12-03T14:00:00Z',selection_proof:'f'.repeat(64)};
const S='2030-12-03T14:00:00Z',F='2030-12-03T15:00:00Z';
const good=(x)=>({status:'local-memory-window-plan',profile:'selected-work-exclusion-launch-v2',statement:packet('local-memory-selected',[row],'none',A),
 plan:{status:'answered',reply:'Plan',tool:'day.reviewed',data:{work_exclusion:{start:x.start,end:x.end},proposal:{work_exclusion:{start:x.start,end:x.end},blocks:[{id:'w',title:'Essay',start:'2030-12-03T15:00:00Z',end:'2030-12-03T16:00:00Z',kind:'work'}]}},authority:'read-only-tools',effects:[],history_scope:'explicit host plan; no model or history mutation'},
 model_use:false,allocation_uses_statement:false,allocation_uses_explicit_window:true,selection_scope:'this-response-only',effects:[],schedule_eligible:false,disclosure:winDisclosure,work_exclusion:{start:x.start,end:x.end},persisted:false});
const btn=(p,t)=>walk(p.get('chat-transcript')).find(x=>x.textContent===t&&typeof x.listeners.click==='function');
const inputs=p=>walk(p.get('chat-transcript')).filter(x=>x.tag==='input');
const cmds=p=>p.calls.map(c=>c.cmd).filter(c=>c!=='model-status');
const shown=p=>p.get('chat-transcript').textContent.includes('One-proposal work exclusion');
async function page(handler=good){const p=await boot();p.handlers['local-memory-list']=()=>packet('local-memory-list',[row]);p.handlers['local-memory-window-plan']=handler;
 p.get('chat-text').value='show local memory';await p.run('sendChat({preventDefault(){}})');btn(p,'Review one-time work exclusion').listeners.click();return p;}
(async()=>{
 const out={};
 {const p=await page();const [s,e]=inputs(p);out.empty=[s.value,e.value];s.value=S;e.value=F;const c=btn(p,'Apply window for this proposal');
  const a=c.listeners.click(),b=c.listeners.click();await a;await b;out.good={shown:shown(p),cmds:cmds(p),request:p.calls.find(x=>x.cmd==='local-memory-window-plan'),disabled:inputs(p).every(x=>x.disabled),busy:p.run('chatBusy')};}
 {const p=await page();btn(p,'Cancel work exclusion').listeners.click();const [s,e]=inputs(p);s.value=S;e.value=F;await btn(p,'Apply window for this proposal').listeners.click();out.cancel={cmds:cmds(p),disabled:inputs(p).every(x=>x.disabled)};}
 out.badInput={};
 for(const [name,s,e] of [['fullwidth','２０３０-12-03T14:00:00Z',F],['seconds','2030-12-03T14:00:30Z',F],['feb30','2030-02-30T14:00:00Z','2030-02-30T15:00:00Z'],['inverted',F,S],['offset','2030-12-03T14:00:00+00:00',F]]){
  const p=await page();const [a,b]=inputs(p);a.value=s;b.value=e;await btn(p,'Apply window for this proposal').listeners.click();out.badInput[name]=cmds(p);}
 out.poison={};
 const muts={'work overlaps':x=>{const v=good(x);v.plan.data.proposal.blocks=[{id:'w',title:'Essay',start:S,end:F,kind:'work'}];return v;},
  'proposal echo missing':x=>{const v=good(x);delete v.plan.data.proposal.work_exclusion;return v;},
  'window drift':x=>{const v=good(x);v.work_exclusion={start:x.start,end:'2030-12-03T15:01:00Z'};return v;},
  'display-only profile':x=>({...good(x),status:'local-memory-plan',profile:'selected-local-plan-launch-v2'}),
  'persisted true':x=>({...good(x),persisted:true}),
  'statement drift':x=>({...good(x),statement:packet('local-memory-selected',[{...row,text:'Other'}],'none',A)})};
 for(const [name,m] of Object.entries(muts)){const p=await page(m);const [s,e]=inputs(p);s.value=S;e.value=F;await btn(p,'Apply window for this proposal').listeners.click();out.poison[name]={shown:shown(p),busy:p.run('chatBusy')};}
 {const p=await page();const [s,e]=inputs(p),apply=btn(p,'Apply window for this proposal');await p.run('clearChat()');   // Clear empties the transcript: keep references
  s.value=S;e.value=F;await apply.listeners.click();out.stale={cmds:cmds(p),disabled:[s,e,apply].every(x=>x.disabled)};}
 process.stdout.write(JSON.stringify(out));
})().catch(e=>{process.stderr.write(String(e&&e.stack||e));process.exitCode=1;});
'''


class DOMTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app = BASE / 'ui' / 'app.js'
        result = subprocess.run(['node', '-e', SCRIPT, str(app)], capture_output=True, text=True, timeout=30)
        if result.returncode or not result.stdout:
            raise AssertionError(result.stderr[-2000:])
        cls.v = json.loads(result.stdout)

    def test_actual_app_blank_fields_one_shot_cancel_stale_bad_input_and_poison(self):
        v = self.v
        self.assertEqual(v['empty'], ['', ''])                                   # never prefilled from the note
        g = v['good']
        self.assertEqual((g['shown'], g['cmds'], g['disabled'], g['busy']), (True, ['local-memory-list', 'local-memory-window-plan'], True, False))
        self.assertEqual((g['request']['start'], g['request']['end'], g['request']['text']),
                         ('2030-12-03T14:00:00Z', '2030-12-03T15:00:00Z', 'Busy 2pm to 6pm 2030-12-03T14:00:00Z'))
        self.assertEqual(v['cancel'], {'cmds': ['local-memory-list'], 'disabled': True})
        for name, commands in v['badInput'].items():
            self.assertEqual(commands, ['local-memory-list'], name)              # client refuses before any request
        for name, item in v['poison'].items():
            self.assertEqual(item, {'shown': False, 'busy': False}, name)
        self.assertEqual(v['stale'], {'cmds': ['local-memory-list', 'chat-clear'], 'disabled': True})   # Clear's own command; no window request


if __name__ == '__main__':
    unittest.main()
